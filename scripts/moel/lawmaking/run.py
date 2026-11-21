"""입법·행정예고 수집부터 DB 적재까지 실행"""
import argparse
import hashlib
import json
from contextlib import contextmanager
from pathlib import Path

from app.collectors.moel.client import CollectionError
from app.collectors.moel.law_board import AttachmentIntegrityError
from app.collectors.moel.lawmaking import DEFAULT_ROOT, collect
from app.collectors.moel.state import load_state, locked, read_state, write_json
from app.db.moel.press import get_connection
from app.documents.chunkers.lawmaking import CHUNK_VERSION
from app.sirens.images import error_code
from scripts.moel.law_attachments import HWPX_VERSION, PDF_VERSION
from scripts.moel.law_embeddings import DIMENSIONS, MODEL, embed_chunks
from scripts.moel.law_load import numeric_id, read_file, read_post, store_originals
from scripts.moel.lawmaking import chunk, load, structure
from scripts.moel.press.run import check_database


LOCK_KEY = 73459211026
NOTICE_COLUMNS = {"content_id", "notice_kind", "notice_number", "announced_on", "opinion_end_date"}


class EmbeddingPending(Exception):
    """임베딩 한도에 도달한 게시물"""


@contextmanager
def database_lock(connection):
    if not connection.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()[0]:
        raise RuntimeError("입법·행정예고 파이프라인이 이미 실행 중입니다.")

    try:
        yield
    finally:
        connection.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))


def check_notice_database(connection):
    check_database(connection)
    columns = connection.execute(
        "SELECT attname FROM pg_attribute WHERE attrelid = to_regclass('legal_notices') "
        "AND attnum > 0 AND NOT attisdropped"
    ).fetchall()
    missing = NOTICE_COLUMNS - {row[0] for row in columns}

    if missing:
        raise ValueError(f"DB 적재 컬럼이 없습니다: legal_notices.{', '.join(sorted(missing))}")


def source_version(post):
    source = {key: value for key, value in post.items() if key != "collected_at"}
    payload = [source, PDF_VERSION, HWPX_VERSION, CHUNK_VERSION, MODEL, DIMENSIONS]

    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def completed_versions(connection, keys):
    if not keys:
        return {}

    return dict(connection.execute(
        """
        SELECT d.external_id, d.metadata->>'pipeline_version'
        FROM source_document d JOIN source_feed f USING (feed_id)
        JOIN content_document cd ON cd.document_id = d.document_id AND cd.item_key = d.external_id
        JOIN legal_notices n USING (content_id)
        WHERE f.code = %s AND d.processing_status = 'processed' AND d.external_id = ANY(%s::text[])
        """,
        (load.FEED["code"], keys),
    ).fetchall())


def run_pipeline(*, root=DEFAULT_ROOT, post_id=None, skip_collection=False, force=False,
                 baseline_size=100, max_pages=1000, max_embeddings=None, connection=None):
    root = Path(root).resolve()

    if post_id is not None and not numeric_id(post_id):
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    if baseline_size < 1 or max_pages < 1 or (max_embeddings is not None and max_embeddings < 0):
        raise ValueError("수집 또는 임베딩 한도가 올바르지 않습니다.")

    if connection is None:
        with get_connection() as connection:
            return run_pipeline(root=root, post_id=post_id, skip_collection=skip_collection, force=force,
                                baseline_size=baseline_size, max_pages=max_pages,
                                max_embeddings=max_embeddings, connection=connection)

    state_path = root / "pipeline" / "state.json"
    summary = {"status": "success", "collection": None, "completed": 0, "skipped": 0,
               "pending": 0, "failed": 0, "embedding_attachments": 0, "documents": []}

    def reserve_embedding():
        nonlocal stage, storage_keys
        if max_embeddings is not None and summary["embedding_attachments"] >= max_embeddings:
            raise EmbeddingPending("임베딩 처리 한도에 도달했습니다.")

        if storage_keys is None:
            stage = "storage"
            storage_keys = store_originals(root, post, board="lawmaking")
            stage = "embedding"

        summary["embedding_attachments"] += 1

    with database_lock(connection), locked(state_path):
        check_notice_database(connection)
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

        collected = read_state(root / "collection" / "state.json", board="lawmaking")["posts"]
        records = root / "structured"
        keys = [post_id] if post_id else sorted(collected.keys() | {path.stem for path in records.glob("*.json")})
        completed = completed_versions(connection, [
            key for key in keys if not force and state.get(key, {}).get("status") == "completed"
        ])

        for key in keys:
            path = records / f"{key}.json"
            stage, version = "collection", None
            storage_keys = None

            try:
                if collected.get(key, {}).get("status", "complete") != "complete":
                    raise ValueError("수집이 완료되지 않았습니다.")

                post, _ = read_post(path)
                version = source_version(post)
                if completed.get(key) == version:
                    summary["skipped"] += 1
                    summary["documents"].append({"post_id": key, "status": "skipped"})
                    continue

                stage = "structure"
                notice_path = structure.process_notice(root, post)
                notice = json.loads(read_file(notice_path))

                for attachment in notice["attachments"]:
                    if attachment["structured_path"] is None:
                        continue

                    stage = "chunk"
                    chunked, _ = chunk.process_attachment(root, notice, attachment)

                    stage = "embedding"
                    output = root / "embeddings" / key / chunked.name
                    embed_chunks(chunked, output, before_request=reserve_embedding)

                stage = "load"
                saved = load.load_article(root, path, connection, storage_keys=storage_keys, pipeline_version=version)
                record = {"post_id": key, "status": "completed", "stage": stage, "version": version,
                          "document_id": saved["document_id"], "chunk_count": saved["chunk_count"]}
            except Exception as error:
                status = "pending" if isinstance(error, EmbeddingPending) else "failed"
                repair = isinstance(error, AttachmentIntegrityError)
                detail = str(error) if isinstance(error, EmbeddingPending) or repair or type(error) is ValueError else type(error).__name__
                if code := error_code(error):
                    detail = f"{detail} ({code})"
                record = {"post_id": key, "status": status, "stage": stage, "version": version, "error": detail}

                if repair:
                    record["repair_attachment"] = True

            state[key] = record
            write_json(state_path, state)
            summary[record["status"]] += 1
            summary["documents"].append(record)

        if summary["failed"] or summary["pending"] or (summary["collection"] or {}).get("failed"):
            summary["status"] = "partial"

    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="처리할 게시물 ID, 수집 범위는 그대로 유지")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--skip-collection", action="store_true", help="저장된 수집 기록부터 처리")
    parser.add_argument("--force", action="store_true", help="완료 건도 원본과 결과 재검증")
    parser.add_argument("--baseline-size", type=int, default=100)
    parser.add_argument("--max-pages", type=int, default=1000)
    parser.add_argument("--max-embeddings", type=int, help="신규 API 요청이 필요한 첨부 수 한도")
    args = parser.parse_args(argv)

    try:
        result = run_pipeline(root=args.data_dir, post_id=args.post_id, skip_collection=args.skip_collection,
                              force=args.force, baseline_size=args.baseline_size, max_pages=args.max_pages,
                              max_embeddings=args.max_embeddings)
    except Exception as error:
        detail = str(error) if type(error) in (ValueError, RuntimeError) else type(error).__name__
        print(json.dumps({"error": detail}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))

    return int(result["status"] != "success")


if __name__ == "__main__":
    raise SystemExit(main())
