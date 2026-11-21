"""법령 게시판 원본 보관과 적재 입력 검증"""
import hashlib
import json
import re
from pathlib import Path

from app.collectors.moel.law_board import (
    AttachmentIntegrityError, attachment_format, attachment_path, verify_attachment,
)
from app.collectors.moel.state import read_state
from app.db.moel.source import get_connection, validate_document
from app.db.moel.law import save_law_document
from app.sirens.images import S3Settings, create_s3_client, error_code
from scripts.moel.law_embeddings import DIMENSIONS, MODEL, read_saved


MIME_TYPES = {".pdf": "application/pdf", ".hwpx": "application/hwp+zip", ".hwp": "application/x-hwp"}


def numeric_id(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9]+", value) is not None


def read_file(path):
    if path.resolve() != path:
        raise ValueError("입력 경로에 심볼릭 링크가 포함되어 있습니다.")

    return path.read_bytes()


def original_key(board, post_id, file_id, digest, suffix):
    return f"moel/{board}/originals/{post_id}/{file_id}/{digest}{suffix}"


def upload_original(source, post_id, file_id, suffix, attachment, *, board, settings=None, client=None):
    try:
        contents = read_file(source)
    except FileNotFoundError as error:
        raise AttachmentIntegrityError("첨부 원본이 없습니다.") from error
    digest = attachment["sha256"]

    if hashlib.sha256(contents).hexdigest() != digest:
        raise AttachmentIntegrityError("원본 파일의 SHA-256이 수집 기록과 다릅니다.")

    key = original_key(board, post_id, file_id, digest, suffix)
    settings = settings or S3Settings.from_environment()
    client = client if client is not None else create_s3_client(settings)

    def head():
        try:
            return client.head_object(Bucket=settings.bucket, Key=key)
        except Exception as error:
            if error_code(error) in {"404", "NoSuchKey", "NotFound"}:
                return None
            raise

    saved = head()

    if saved is None:
        try:
            client.put_object(Bucket=settings.bucket, Key=key, Body=contents,
                              ContentType=attachment["mime_type"], Metadata={"sha256": digest}, IfNoneMatch="*")
        except Exception as error:
            if error_code(error) not in {"412", "PreconditionFailed"}:
                raise

        saved = head()

    if (not saved or saved.get("ContentLength") != len(contents)
            or saved.get("Metadata", {}).get("sha256") != digest):
        raise ValueError("S3 원본 검증에 실패했습니다.")

    return key


def prepare_original(root, post_id, attachment):
    file_id = attachment["file_id"]

    if not numeric_id(file_id) or not attachment.get("source_url"):
        raise ValueError("첨부 ID 또는 원본 URL이 올바르지 않습니다.")

    filename = attachment["filename"]
    source = attachment_path(root, post_id, attachment)
    suffix = attachment_format(source, filename)
    digest = verify_attachment(source, attachment["sha256"])

    item = {
        "external_file_key": file_id, "original_filename": filename, "source_url": attachment["source_url"],
        "sha256": digest, "mime_type": MIME_TYPES.get(suffix), "storage_key": None,
    }

    return source, suffix, item


def store_originals(root, post, *, board):
    post_id = post["post_id"]
    prepared = [prepare_original(root, post_id, attachment) for attachment in post["attachments"]]
    keys = [item["external_file_key"] for _, _, item in prepared]

    if len(keys) != len(set(keys)):
        raise ValueError("중복된 첨부파일 ID가 있습니다.")

    return {
        item["external_file_key"]: upload_original(source, post_id, item["external_file_key"], suffix, item, board=board)
        for source, suffix, item in prepared if suffix in MIME_TYPES
    }


def prepare_attachment(root, post, attachment, expected_chunks):
    post_id, file_id = post["post_id"], attachment["file_id"]
    source, suffix, item = prepare_original(root, post_id, attachment)

    if suffix not in {".pdf", ".hwpx"}:
        return source, suffix, item

    relative = Path(post_id) / f"{file_id}.json"
    structured = json.loads(read_file(root / "structured" / relative))
    chunk_raw = read_file(root / "chunks" / relative)
    chunked = json.loads(chunk_raw)
    embedding_path = root / "embeddings" / relative
    provenance = {
        "external_id": post_id, "attachment_file_id": file_id, "source_url": post["source_url"],
        "attachment_source_url": attachment["source_url"], "source_sha256": item["sha256"],
        "source_format": suffix[1:], "source_file": str(source),
    }

    for document in (structured, chunked):
        if any(document.get(key) != value for key, value in provenance.items()):
            raise ValueError("구조화 또는 청크 JSON의 원본 정보가 수집 기록과 다릅니다.")

    expected = expected_chunks(structured, attachment)
    chunks = chunked["chunks"]

    if not chunks or any(chunked.get(key) != value for key, value in expected.items()):
        raise ValueError("청크 JSON이 현재 구조화 결과와 다릅니다.")

    if embedding_path.resolve() != embedding_path:
        raise ValueError("임베딩 경로에 심볼릭 링크가 포함되어 있습니다.")

    embedded = read_saved(embedding_path, {
        "model": MODEL, "dimensions": DIMENSIONS, "input_file_hash": hashlib.sha256(chunk_raw).hexdigest(),
        "external_id": post_id, "attachment_file_id": file_id, "chunk_version": chunked["chunk_version"],
        "input_hash": chunked["input_hash"],
    }, chunks)

    if embedded is None:
        raise ValueError("완성된 임베딩 JSON이 청크 입력과 일치하지 않습니다.")

    item.update(extraction_version=structured["extraction_version"], embedding_model=MODEL,
                chunks=[{**chunk, "embedding": row["embedding"]}
                        for chunk, row in zip(chunks, embedded["embeddings"], strict=True)])
    return source, suffix, item


def read_post(path):
    payload = read_file(path)
    post = json.loads(payload)
    post_id = post["post_id"]

    if not numeric_id(post_id) or post_id != path.stem or not post.get("source_url") or not post.get("title"):
        raise ValueError("수집 기록의 게시물 ID 또는 출처가 올바르지 않습니다.")

    if not isinstance(post["title"], str) or len(post["title"]) > 500:
        raise ValueError("게시물 제목이 content.title 길이를 초과합니다.")

    return post, payload


def completed_versions(connection, keys, *, feed_code, require_notice=False):
    if not keys:
        return {}

    notice_join = "JOIN legal_notices n USING (content_id)" if require_notice else ""
    return dict(connection.execute(
        f"""
        SELECT d.external_id, d.metadata->>'pipeline_version'
        FROM source_document d JOIN source_feed f USING (feed_id)
        JOIN content_document cd ON cd.document_id = d.document_id AND cd.item_key = d.external_id
        {notice_join}
        WHERE f.code = %s AND d.processing_status = 'processed' AND d.external_id = ANY(%s::text[])
        """,
        (feed_code, keys),
    ).fetchall())


def load_document(root, post, article, feed, connection, *, board, expected_chunks, save_details=None,
                  settings=None, client=None, storage_keys=None):
    post_id = post["post_id"]
    entry = read_state(root / "collection" / "state.json", board=board)["posts"].get(post_id)

    if entry is not None and entry["status"] != "complete":
        raise ValueError("수집이 완료되지 않았습니다.")

    manifest = post.get("attachment_manifest")
    complete_manifest = (
        entry is not None and entry.get("record_sha256") == article["payload_hash"]
        and manifest == [attachment["file_id"] for attachment in post["attachments"]]
    )
    if entry is not None and (manifest is not None or "record_sha256" in entry) and not complete_manifest:
        raise ValueError("확인된 첨부 목록과 수집 기록이 다릅니다.")

    prepared = [prepare_attachment(root, post, attachment, expected_chunks) for attachment in post["attachments"]]
    attachments = [item for _, _, item in prepared]
    validate_document(feed, article, attachments, board=board)

    for source, suffix, item in prepared:
        if suffix in MIME_TYPES:
            file_id = item["external_file_key"]
            if storage_keys is None:
                item["storage_key"] = upload_original(
                    source, post_id, file_id, suffix, item, board=board, settings=settings, client=client,
                )
            elif storage_keys.get(file_id) == original_key(board, post_id, file_id, item["sha256"], suffix):
                item["storage_key"] = storage_keys[file_id]
            else:
                raise ValueError("확인한 S3 원본 키가 현재 첨부와 다릅니다.")

    return save_law_document(feed, article, attachments, connection, board=board, save_details=save_details,
                             complete_manifest=complete_manifest)


def run_load(root, post_id, connection, load_article):
    root = Path(root).resolve()

    if post_id is not None and not numeric_id(post_id):
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    paths = [root / "structured" / f"{post_id}.json"] if post_id else sorted((root / "structured").glob("*.json"))

    if not paths:
        raise ValueError("수집 기록이 없습니다.")

    if connection is None:
        with get_connection() as connection:
            return run_load(root, post_id, connection, load_article)

    result = {"processed": 0, "failed": 0, "documents": [], "errors": []}

    for path in paths:
        try:
            saved = load_article(root, path, connection)
        except Exception as error:
            detail = str(error) if type(error) in (ValueError, AttachmentIntegrityError) else type(error).__name__
            result["failed"] += 1
            result["errors"].append({"post_id": path.stem, "error": detail})
            continue

        result["processed"] += 1
        result["documents"].append({"post_id": path.stem, "chunk_count": saved["chunk_count"]})

    return result
