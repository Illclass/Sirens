"""고용노동부 훈령·예규·고시 수집부터 DB 적재까지 실행."""
import argparse
import hashlib
import json
from contextlib import ExitStack, contextmanager
from pathlib import Path

from openai import APIStatusError

from app.collectors.moel.client import CollectionError
from app.collectors.moel.instruction import CHUNKED_FORMATS, DEFAULT_ROOT, collect
from app.collectors.moel.law_board import (
    AttachmentIntegrityError, attachment_format, attachment_path, numeric_id, validate_collection_manifest,
)
from app.collectors.moel.state import load_state, locked, read_state, write_json
from app.collectors.moel.storage import store_originals
from app.db.moel.law import completed_versions
from app.db.moel.schema import check_database
from app.db.moel.source import get_connection
from app.documents.chunkers.instruction import CHUNK_VERSION, LAYOUT_CHUNK_VERSION
from app.documents.instruction_legacy import LEGACY_CHUNK_VERSION, LEGACY_EXTRACTION_VERSIONS
from app.storage.s3_client import error_code
from scripts.moel.instruction import chunk, load, structure
from scripts.moel.law_common.cli import print_result
from scripts.moel.embed_chunks import DIMENSIONS, MODEL, embed_chunks
from scripts.moel.law_common.load_post import read_post
from scripts.moel.law_common.structure_attachment import HWPX_VERSION


LOCK_KEY = 73459211027


class EmbeddingPending(Exception):
    """신규 임베딩 한도에 도달했습니다."""


@contextmanager
def database_lock(connection):
    if not connection.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()[0]:
        raise RuntimeError("훈령·예규·고시 파이프라인이 이미 실행 중입니다.")

    try:
        yield
    finally:
        connection.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))


def source_version(post, *, archive_originals=True):
    source = {key: value for key, value in post.items() if key != "collected_at"}
    payload = [source, structure.PDF_VERSION, HWPX_VERSION,
               CHUNK_VERSION, LAYOUT_CHUNK_VERSION, MODEL, DIMENSIONS]

    if any(Path(item.get("filename") or "").suffix.lower() in LEGACY_EXTRACTION_VERSIONS
           for item in post.get("attachments", ())):
        payload.extend((LEGACY_EXTRACTION_VERSIONS, LEGACY_CHUNK_VERSION))

    if not archive_originals:
        payload.append("without-s3")

    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def run_local(root, post_id, *, skip_collection, baseline_size, max_pages):
    with locked(root / "pipeline" / "state.json"):
        collected = None if skip_collection else collect(root=root, baseline_size=baseline_size, max_pages=max_pages)
        with locked(root / "collection" / "state.json"):
            structured = structure.run_structure(root, post_id, restore_missing=False)
            chunked = chunk.run_chunk(root, post_id, structured_paths=structured["outputs"])
    failed = sum(stage["failed"] for stage in (collected, structured, chunked) if stage is not None)
    return {"collection": collected, "structure": structured, "chunk": chunked, "failed": failed}


def run_pipeline(*, root=DEFAULT_ROOT, post_id=None, skip_collection=False, baseline_size=100, max_pages=1000,
                 max_embeddings=None, force=False, local_only=False, connection=None, archive_originals=True):
    if post_id is not None and not numeric_id(post_id):
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    if baseline_size < 1 or max_pages < 1 or (max_embeddings is not None and max_embeddings < 0):
        raise ValueError("수집 또는 임베딩 한도가 올바르지 않습니다.")

    root = Path(root).resolve()

    if local_only:
        return run_local(root, post_id, skip_collection=skip_collection, baseline_size=baseline_size, max_pages=max_pages)

    if connection is None:
        with get_connection() as connection:
            return run_pipeline(root=root, post_id=post_id, skip_collection=skip_collection,
                                baseline_size=baseline_size, max_pages=max_pages,
                                max_embeddings=max_embeddings, force=force, connection=connection,
                                archive_originals=archive_originals)

    state_path = root / "pipeline" / "state.json"
    summary = {"collection": None, "completed": 0, "skipped": 0, "pending": 0, "failed": 0,
               "embedding_attachments": 0, "total_tokens": 0, "documents": []}

    def reserve_embedding():
        nonlocal stage, storage_keys

        if max_embeddings is not None and summary["embedding_attachments"] >= max_embeddings:
            raise EmbeddingPending("신규 임베딩 처리 한도에 도달했습니다.")

        if archive_originals and storage_keys is None:
            stage = "storage"
            storage_keys = store_originals(root, post, board=load.BOARD)
            stage = "embedding"

        summary["embedding_attachments"] += 1

    with database_lock(connection), locked(state_path), ExitStack() as source_locks:
        check_database(connection)
        state = load_state(state_path)

        if not skip_collection:
            repair_ids = {key for key, record in state.items()
                          if record.get("status") == "failed" and record.get("repair_attachment")
                          and (post_id is None or key == post_id)}
            try:
                summary["collection"] = collect(root=root, baseline_size=baseline_size, max_pages=max_pages,
                                                verify_completed=force, repair_ids=repair_ids)
            except (CollectionError, OSError, ValueError) as error:
                summary["collection"] = {"failed": 1, "error": type(error).__name__}

        collection_path = root / "collection" / "state.json"
        source_locks.enter_context(locked(collection_path))
        collected = read_state(collection_path, board=load.BOARD)["posts"]
        directory = root / "structured"
        keys = [post_id] if post_id else sorted(collected.keys() | {p.stem for p in directory.glob("*.json")})

        if not keys:
            raise ValueError("수집 기록이 없습니다.")

        completed = completed_versions(
            connection, [key for key in keys if not force and state.get(key, {}).get("status") == "completed"],
            feed_code=load.FEED["code"],
        )

        for key in keys:
            path = directory / f"{key}.json"
            stage, version, storage_keys = "collection", None, None
            try:
                entry = collected.get(key)

                if entry and entry["status"] != "complete":
                    raise ValueError("수집이 완료되지 않았습니다.")

                post, payload = read_post(path)
                payload_hash = hashlib.sha256(payload).hexdigest()
                validate_collection_manifest(post, payload_hash, entry)
                version = source_version(post, archive_originals=archive_originals)
                valid_versions = {version}

                if not archive_originals:
                    valid_versions.add(source_version(post))

                if completed.get(key) in valid_versions:
                    summary["skipped"] += 1
                    summary["documents"].append({"post_id": key, "status": "skipped"})
                    continue

                for item in post["attachments"]:
                    stage = "structure"
                    source = attachment_path(root, key, item, board=load.BOARD if archive_originals else None)

                    if attachment_format(source, item["filename"]) not in CHUNKED_FORMATS:
                        continue

                    structured, _ = structure.process_attachment(root, post, item)
                    stage = "chunk"
                    chunked, _ = chunk.process_document(root, structured)
                    stage = "embedding"
                    output = root / "embeddings" / key / chunked.name
                    _, tokens = embed_chunks(chunked, output, before_request=reserve_embedding)
                    summary["total_tokens"] += tokens

                stage = "load"
                saved = load.load_article(root, path, connection, storage_keys=storage_keys, pipeline_version=version,
                                          expected_post_sha256=payload_hash, archive_originals=archive_originals)
                record = {"post_id": key, "status": "completed", "stage": stage, "version": version,
                          "document_id": saved["document_id"], "chunk_count": saved["chunk_count"]}
            except Exception as error:
                status = "pending" if isinstance(error, EmbeddingPending) else "failed"
                detail = str(error) if isinstance(error, (EmbeddingPending, AttachmentIntegrityError, ValueError)) else type(error).__name__
                code = (f"HTTP {error.status_code}" if isinstance(error, APIStatusError)
                        else error_code(error) if isinstance(getattr(error, "response", None), dict) else "")

                if code:
                    detail = f"{detail} ({code})"

                record = {"post_id": key, "status": status, "stage": stage, "version": version, "error": detail}

                if isinstance(error, AttachmentIntegrityError) or (
                    isinstance(error, FileNotFoundError) and stage == "collection" and key in collected
                ):
                    record["repair_attachment"] = True
            state[key] = record
            write_json(state_path, state)
            summary[record["status"]] += 1
            summary["documents"].append(record)

        summary["status"] = "partial" if summary["failed"] or summary["pending"] or (
            summary["collection"] or {}
        ).get("failed") else "success"
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="처리할 게시물 ID")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--skip-collection", action="store_true", help="저장된 수집 기록부터 처리")
    parser.add_argument("--baseline-size", type=int, default=100)
    parser.add_argument("--max-pages", type=int, default=1000)
    parser.add_argument("--max-embeddings", type=int, help="신규 API 요청이 필요한 첨부 수 한도")
    parser.add_argument("--force", action="store_true", help="적재 완료 건도 재검증")
    parser.add_argument("--local-only", action="store_true", help="구조화·청킹까지만 실행")
    parser.add_argument("--without-s3", action="store_true", help="원본 다운로드 URL과 SHA-256으로 적재")
    args = parser.parse_args(argv)
    try:
        result = run_pipeline(root=args.data_dir, post_id=args.post_id, skip_collection=args.skip_collection,
                              baseline_size=args.baseline_size, max_pages=args.max_pages,
                              max_embeddings=args.max_embeddings, force=args.force, local_only=args.local_only,
                              archive_originals=not args.without_s3)
    except Exception as error:
        detail = str(error) if type(error) in (CollectionError, ValueError, RuntimeError) else type(error).__name__
        print_result({"error": detail})
        return 1
    print_result(result)
    return int(result.get("status", "success") != "success" or result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
