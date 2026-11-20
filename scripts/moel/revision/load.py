"""제·개정 법령 원본을 S3에 보관하고 게시물·청크를 DB에 적재"""
import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path

from app.collectors.moel.revision import BOARD_URL, DEFAULT_ROOT
from app.db.moel.press import get_connection, validate_attachment
from app.db.moel.revision import save_revision
from app.documents.chunkers.revision import chunk_document
from app.sirens.images import S3Settings, create_s3_client, error_code
from scripts.moel.revision.embed import DIMENSIONS, MODEL, read_saved


FEED = {
    "code": "MOEL_REVISION", "organization": "MOEL", "name": "고용노동부 최근 제·개정 법령",
    "dataset_type": "LAW", "list_url": BOARD_URL,
}
MIME_TYPES = {".pdf": "application/pdf", ".hwpx": "application/hwp+zip", ".hwp": "application/x-hwp"}


def numeric_id(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9]+", value) is not None


def read_file(path):
    if path.resolve() != path:
        raise ValueError("입력 경로에 심볼릭 링크가 포함되어 있습니다.")

    return path.read_bytes()


def upload_original(source, post_id, file_id, suffix, attachment, *, settings=None, client=None):
    contents = read_file(source)
    digest = attachment["sha256"]

    if hashlib.sha256(contents).hexdigest() != digest:
        raise ValueError("원본 파일의 SHA-256이 수집 기록과 다릅니다.")

    key = f"moel/revision/originals/{post_id}/{file_id}/{digest}{suffix}"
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


def prepare_attachment(root, post, attachment):
    post_id, file_id = post["post_id"], attachment["file_id"]

    if not numeric_id(file_id) or not attachment.get("source_url"):
        raise ValueError("첨부 ID 또는 원본 URL이 올바르지 않습니다.")

    filename = attachment["filename"]
    suffix = Path(filename).suffix.lower()
    local = Path(attachment["local_path"])

    if local.parts[:-1] != ("attachments", post_id) or not local.name.startswith(f"{file_id}_"):
        raise ValueError("수집 기록의 첨부 경로가 올바르지 않습니다.")

    source = root / local
    digest = hashlib.sha256(read_file(source)).hexdigest()

    if digest != attachment["sha256"]:
        raise ValueError("원본 파일의 SHA-256이 수집 기록과 다릅니다.")

    item = {
        "external_file_key": file_id, "original_filename": filename, "source_url": attachment["source_url"],
        "sha256": digest, "mime_type": MIME_TYPES.get(suffix), "storage_key": None,
    }

    if suffix not in {".pdf", ".hwpx"}:
        return source, suffix, item

    relative = Path(post_id) / f"{file_id}.json"
    structured = json.loads(read_file(root / "structured" / relative))
    chunk_raw = read_file(root / "chunks" / relative)
    chunked = json.loads(chunk_raw)
    embedding_path = root / "embeddings" / relative
    provenance = {
        "external_id": post_id, "attachment_file_id": file_id, "source_url": post["source_url"],
        "attachment_source_url": attachment["source_url"], "source_sha256": digest,
        "source_format": suffix[1:], "source_file": str(source),
    }

    for document in (structured, chunked):
        if any(document.get(key) != value for key, value in provenance.items()):
            raise ValueError("구조화 또는 청크 JSON의 원본 정보가 수집 기록과 다릅니다.")

    expected = chunk_document(structured, {key: structured.get(key) for key in ("title", "registered_at")})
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
    validate_attachment(item)

    return source, suffix, item


def load_article(root, path, connection, *, settings=None, client=None):
    payload = read_file(path)
    post = json.loads(payload)
    post_id = post["post_id"]

    if not numeric_id(post_id) or post_id != path.stem or not post.get("source_url") or not post.get("title"):
        raise ValueError("수집 기록의 게시물 ID 또는 출처가 올바르지 않습니다.")

    article = {
        "external_id": post_id, "source_url": post["source_url"], "title": post["title"],
        "document_kind": "law_revision", "published_date": date.fromisoformat(post["registered_at"].replace(".", "-")),
        "body_text": post.get("body"), "raw_payload": post, "payload_hash": hashlib.sha256(payload).hexdigest(),
        "metadata": {key: post[key] for key in ("law_type", "department", "contact_name", "contact_phone")
                     if post.get(key) is not None},
    }

    prepared = [prepare_attachment(root, post, attachment) for attachment in post["attachments"]]
    attachments = [item for _, _, item in prepared]
    keys = [item["external_file_key"] for item in attachments]

    if len(keys) != len(set(keys)):
        raise ValueError("중복된 첨부파일 ID가 있습니다.")

    for source, suffix, item in prepared:
        if suffix in MIME_TYPES:
            item["storage_key"] = upload_original(
                source, post_id, item["external_file_key"], suffix, item, settings=settings, client=client,
            )

    return save_revision(FEED, article, attachments, connection)


def run_load(root=DEFAULT_ROOT, post_id=None, connection=None):
    root = Path(root).resolve()

    if post_id is not None and not numeric_id(post_id):
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    paths = [root / "structured" / f"{post_id}.json"] if post_id else sorted((root / "structured").glob("*.json"))

    if not paths:
        raise ValueError("수집 기록이 없습니다.")

    if connection is None:
        with get_connection() as connection:
            return run_load(root, post_id, connection)

    result = {"processed": 0, "failed": 0, "documents": [], "errors": []}

    for path in paths:
        try:
            saved = load_article(root, path, connection)
        except Exception as error:
            detail = str(error) if type(error) is ValueError else type(error).__name__
            result["failed"] += 1
            result["errors"].append({"post_id": path.stem, "error": detail})
            continue

        result["processed"] += 1
        result["documents"].append({"post_id": path.stem, "chunk_count": saved["chunk_count"]})

    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="생략하면 수집된 전체 게시물 처리")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()

    try:
        result = run_load(args.data_dir, args.post_id)
    except Exception as error:
        print(json.dumps({"error": type(error).__name__}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))

    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
