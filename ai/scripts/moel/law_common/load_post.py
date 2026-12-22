"""법령 게시물 적재 입력 검증과 저장 실행."""
import hashlib
import json
from pathlib import Path

from app.collectors.moel.instruction import CHUNKED_FORMATS
from app.collectors.moel.law_board import (
    AttachmentIntegrityError, numeric_id, read_file, validate_collection_manifest,
)
from app.collectors.moel.state import read_state
from app.collectors.moel.storage import prepare_original, resolve_original_keys
from app.db.moel.law import save_law_document
from app.db.moel.source import get_connection, validate_document
from app.storage.originals import cleanup_committed_originals
from scripts.moel.embed_chunks import DIMENSIONS, MODEL, read_saved


def read_verified_chunks(root, post, attachment, expected_chunks, *, source, suffix):
    post_id, file_id = post["post_id"], attachment["file_id"]
    relative = Path(post_id) / f"{file_id}.json"
    structured = json.loads(read_file(root / "structured" / relative))
    chunk_raw = read_file(root / "chunks" / relative)
    chunked = json.loads(chunk_raw)
    provenance = {
        "external_id": post_id, "attachment_file_id": file_id, "source_url": post["source_url"],
        "attachment_source_url": attachment["source_url"], "source_sha256": attachment["sha256"],
        "source_format": suffix[1:], "source_file": str(source),
    }

    for document in (structured, chunked):
        if any(document.get(key) != value for key, value in provenance.items()):
            raise ValueError("구조화 또는 청크 JSON의 원본 정보가 수집 기록과 다릅니다.")

    expected = expected_chunks(structured, attachment)
    chunks = chunked["chunks"]

    if not chunks or any(chunked.get(key) != value for key, value in expected.items()):
        raise ValueError("청크 JSON이 현재 구조화 결과와 다릅니다.")

    return structured, chunked, chunk_raw


def prepare_attachment(root, post, attachment, expected_chunks, *, board="revision", archive_originals=True,
                       settings=None, client=None):
    post_id, file_id = post["post_id"], attachment["file_id"]
    source, suffix, item = prepare_original(root, post_id, attachment, board=board, restore_missing=archive_originals,
                                           settings=settings, client=client)

    formats = CHUNKED_FORMATS if board == "instruction" else {".pdf", ".hwpx"}

    if suffix not in formats:
        return source, suffix, item

    structured, chunked, chunk_raw = read_verified_chunks(
        root, post, attachment, expected_chunks, source=source, suffix=suffix,
    )
    chunks = chunked["chunks"]
    embedding_path = root / "embeddings" / post_id / f"{file_id}.json"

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


def load_document(root, post, article, feed, connection, *, board, expected_chunks, save_details=None,
                  settings=None, client=None, storage_keys=None, archive_originals=True):
    if not archive_originals and board != "instruction":
        raise ValueError("원문 URL 기반 적재는 훈령·예규·고시에만 지원됩니다.")

    post_id = post["post_id"]
    entry = read_state(root / "collection" / "state.json", board=board)["posts"].get(post_id)

    complete_manifest = validate_collection_manifest(post, article["payload_hash"], entry)

    prepared = [prepare_attachment(root, post, attachment, expected_chunks, board=board,
                                   archive_originals=archive_originals, settings=settings, client=client)
                for attachment in post["attachments"]]
    attachments = [item for _, _, item in prepared]
    validate_document(feed, article, attachments, board=board)

    keys = {}

    if archive_originals:
        keys = resolve_original_keys(
            prepared, post_id, board=board, settings=settings, client=client, verified_keys=storage_keys,
        )

    for item in attachments:
        item["storage_key"] = keys.get(item["external_file_key"])

    result = save_law_document(feed, article, attachments, connection, board=board, save_details=save_details,
                               complete_manifest=complete_manifest, archive_originals=archive_originals)
    originals = [(source, item["storage_key"], item["sha256"]) for source, _, item in prepared if item["storage_key"]]
    cleanup_committed_originals(connection, originals, settings=settings, client=client, replace=True)

    return result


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
