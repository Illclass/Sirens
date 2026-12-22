"""검증된 재해조사보고서와 로컬 벡터를 PostgreSQL에 적재."""
import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path

import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from psycopg.pq import TransactionStatus

from app.collectors.moel.client import CollectionError
from app.collectors.moel.investigation import (
    DEFAULT_ROOT, LIST_URL, local_path, original_path, read_post, report_original,
)
from app.collectors.moel.state import locked
from app.db.moel.investigation import check_investigation_database, save_investigation
from app.db.moel.source import get_connection
from app.storage.original_keys import investigation_storage_key
from app.storage.originals import remember_original, remove_local_original, store_original_bytes
from app.storage.s3_client import S3BucketSettings, create_s3_client
from scripts.moel.investigation.embed import prepare_document
from scripts.moel.embed_chunks import DIMENSIONS, MODEL, read_saved


FEED = {
    "code": "MOEL_ACCIDENT_INVESTIGATION",
    "organization": "MOEL",
    "name": "고용노동부 재해조사보고서",
    "dataset_type": "MOEL",
    "list_url": LIST_URL,
}


def _prepare_attachment(root, post, attachment):
    post_id = post["post_id"]
    file_id = attachment["file_id"]
    filename = f"{file_id}.json"
    path = local_path(root, "chunks", post_id, filename)
    raw = path.read_bytes()
    document = json.loads(raw)
    prepared = prepare_document(root, path, document, restore_missing=False)
    saved = read_saved(
        local_path(root, "embeddings", post_id, filename),
        {
            "model": MODEL,
            "dimensions": DIMENSIONS,
            "input_file_hash": hashlib.sha256(raw).hexdigest(),
            "external_id": post_id,
            "attachment_file_id": file_id,
            "chunk_version": prepared["chunk_version"],
            "input_hash": prepared["input_hash"],
        },
        prepared["chunks"],
    )

    if saved is None:
        raise ValueError("완성된 임베딩 파일이 현재 청크와 일치하지 않습니다.")

    chunks = []

    for index, (chunk, vector) in enumerate(zip(document["chunks"], saved["embeddings"], strict=True)):
        start, end = chunk["page_start"], chunk["page_end"]

        if type(start) is not int or type(end) is not int or not 1 <= start <= end <= document["page_count"]:
            raise ValueError("청크 근거 페이지가 PDF 범위를 벗어났습니다.")

        chunks.append({
            "chunk_id": chunk["chunk_id"],
            "chunk_index": index,
            "chunk_version": prepared["chunk_version"],
            "input_hash": prepared["input_hash"],
            "page_start": start,
            "page_end": end,
            "text": vector["text"],
            "embedding": vector["embedding"],
        })

    return {
        "external_file_key": file_id,
        "original_filename": attachment["original_filename"],
        "source_url": attachment["source_url"],
        "mime_type": "application/pdf",
        "sha256": attachment["sha256"],
        "extraction_version": document["structure_version"],
        "embedding_model": MODEL,
        "chunks": chunks,
    }, document


def _case_details(post, documents):
    passages = {"overview": [], "cause": [], "prevention": []}

    for document in documents:
        for chunk in document["chunks"]:
            if chunk["kind"] in passages:
                passages[chunk["kind"]].extend(
                    element["text"] for element in chunk["evidence"] if element["kind"] == "paragraph"
                )

    severity = post.get("severity") or ""
    minimum = re.search(r"(\d+)\s*(?:인|명)\s*이상\s*사망", severity)
    return {
        **post,
        "accident_date": date.fromisoformat(post["accident_date"]),
        "fatality_count": 0 if "사망자 없음" in severity else None,
        "fatality_count_min": int(minimum[1]) if minimum else None,
        "accident_summary": "\n".join(passages["overview"]) or None,
        "causes": "\n".join(passages["cause"]) or None,
        "prevention_measures": "\n".join(passages["prevention"]) or None,
    }


def load_post(root, post_id, connection, *, archive_originals=True, delete_local_originals=None,
              settings=None, client=None):
    if delete_local_originals is None:
        delete_local_originals = archive_originals and getattr(connection, "autocommit", False) is True

    if delete_local_originals and (
        not archive_originals or not connection.autocommit or connection.info.transaction_status != TransactionStatus.IDLE
    ):
        raise ValueError("원본 삭제에는 S3 보관과 독립된 DB 트랜잭션이 필요합니다.")

    post = read_post(root, post_id)

    if archive_originals:
        for item in post["attachments"]:
            report_original(root, post_id, item, settings=settings, client=client)

    prepared = [_prepare_attachment(root, post, item) for item in post["attachments"]]
    attachments, documents = zip(*prepared, strict=True)
    case = _case_details(post, documents)
    raw = local_path(root, "raw", f"{post_id}.json").read_bytes()
    article = {
        "external_id": post_id,
        "source_url": post["source_url"],
        "title": post["title"],
        "document_kind": "accident_investigation",
        "source_category": post.get("accident_type"),
        "published_date": date.fromisoformat(post["published_date"]),
        "body_text": case["accident_summary"],
        "metadata": {
            "date_checks": {
                document["attachment"]["file_id"]: document["accident_date_check"]["status"]
                for document in documents
            },
        },
        "raw_payload": post,
        "payload_hash": hashlib.sha256(raw).hexdigest(),
    }

    originals = []

    if archive_originals:
        settings = settings or S3BucketSettings.from_environment()
        client = client if client is not None else create_s3_client(settings)

        for attachment in attachments:
            file_id = attachment["external_file_key"]
            digest = attachment["sha256"]
            source = original_path(root, post_id, file_id)
            key = investigation_storage_key(post_id, file_id, digest)
            attachment["storage_key"] = store_original_bytes(
                key, source.read_bytes(), digest, "application/pdf", settings=settings, client=client,
            )
            originals.append((source, key, digest))

    saved = save_investigation(FEED, article, attachments, case, connection)

    for source, key, digest in originals:
        if delete_local_originals:
            remove_local_original(source, key, digest, settings=settings, client=client, record_archive=True)
        else:
            remember_original(source, key, digest)

    return saved


def run_load(root=DEFAULT_ROOT, post_id=None, *, connection, archive_originals=True, delete_local_originals=None):
    root = Path(root).resolve()

    if post_id is not None and (not post_id.isascii() or not post_id.isdigit()):
        raise ValueError("게시물 ID는 숫자만 지정하세요.")

    result = {"processed": 0, "failed": 0, "documents": [], "errors": []}
    with locked(local_path(root, "collection", "investigation.json")):
        directory = local_path(root, "raw")
        keys = [post_id] if post_id else sorted(path.stem for path in directory.glob("*.json"))

        if not keys:
            raise ValueError("수집 기록이 없습니다.")

        check_investigation_database(connection)

        for key in keys:
            try:
                saved = load_post(root, key, connection, archive_originals=archive_originals,
                                  delete_local_originals=delete_local_originals)
            except (CollectionError, OSError, ValueError, TypeError, KeyError,
                    psycopg.Error, BotoCoreError, ClientError) as error:
                result["failed"] += 1
                detail = str(error) if isinstance(error, (CollectionError, ValueError)) else type(error).__name__
                result["errors"].append({"post_id": key, "error": detail})
                continue

            result["processed"] += 1
            result["documents"].append({"post_id": key, **saved})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="생략하면 전체 수집 기록 처리")
    parser.add_argument("--data-dir", "--root", dest="root", type=Path, default=DEFAULT_ROOT)
    storage = parser.add_mutually_exclusive_group()
    storage.add_argument("--without-s3", action="store_true", help="원본 다운로드 URL과 SHA-256으로 적재")
    storage.add_argument("--delete-local-originals", action="store_true", help="S3 검증과 적재 커밋 후 로컬 PDF 삭제")
    args = parser.parse_args()

    try:
        with get_connection() as connection:
            result = run_load(args.root, args.post_id, connection=connection, archive_originals=not args.without_s3,
                              delete_local_originals=True if args.delete_local_originals else None)
    except (CollectionError, OSError, ValueError, psycopg.Error) as error:
        detail = str(error) if isinstance(error, (CollectionError, ValueError)) else type(error).__name__
        print(json.dumps({"error": detail}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
