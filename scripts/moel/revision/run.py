"""제·개정 법령 수집부터 DB 적재까지 실행"""
import argparse
import hashlib
import json
from contextlib import contextmanager
from pathlib import Path

from app.collectors.moel.client import CollectionError
from app.collectors.moel.law_board import AttachmentIntegrityError, attachment_format, attachment_path, numeric_id
from app.collectors.moel.revision import DEFAULT_ROOT, collect
from app.collectors.moel.state import load_state, locked, read_state, write_json
from app.collectors.moel.storage import store_originals
from app.db.moel.law import completed_versions
from app.db.moel.schema import check_database
from app.db.moel.source import get_connection
from app.documents.chunkers.revision import CHUNK_VERSION
from app.storage.s3_client import error_code
from scripts.moel.law_common.load_post import read_post
from scripts.moel.law_common.structure_attachment import HWPX_VERSION
from scripts.moel.revision import chunk, embed, load, structure


LOCK_KEY = 73459211025


class EmbeddingPending(Exception):
    """임베딩 한도에 도달한 게시물"""


@contextmanager
def database_lock(connection):
    """같은 DB를 쓰는 법령 배치의 동시 실행 방지"""

    if not connection.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()[0]:
        raise RuntimeError("제·개정 법령 파이프라인이 이미 실행 중입니다.")

    try:
        yield
    finally:
        connection.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))


def source_version(post):
    """수집 시각을 제외한 게시물 정보와 처리 버전으로 완료 여부 판단"""

    source = {key: value for key, value in post.items() if key != "collected_at"}
    payload = [source, structure.PDF_VERSION, HWPX_VERSION,
               CHUNK_VERSION, embed.MODEL, embed.DIMENSIONS]

    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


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
            storage_keys = store_originals(root, post, board="revision")
            stage = "embedding"

        summary["embedding_attachments"] += 1

    with database_lock(connection), locked(state_path):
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
                # 목록 조회에 실패해도 이전에 수집한 건은 처리
                summary["collection"] = {"failed": 1, "error": type(error).__name__}

        collected = read_state(root / "collection" / "state.json")["posts"]
        records_dir = root / "structured"
        paths = [records_dir / f"{post_id}.json"] if post_id else sorted(records_dir.glob("*.json"))
        completed = completed_versions(
            connection,
            [path.stem for path in paths if not force and state.get(path.stem, {}).get("status") == "completed"],
            feed_code=load.FEED["code"],
        )

        for path in paths:
            key = path.stem
            stage = "collection"
            version = None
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

                for attachment in post["attachments"]:
                    stage = "structure"
                    source = attachment_path(root, key, attachment, board="revision")

                    if attachment_format(source, attachment["filename"]) not in {".pdf", ".hwpx"}:
                        continue

                    structured, _ = structure.process_attachment(root, post, attachment)

                    stage = "chunk"
                    chunked, _ = chunk.process_document(root, structured)

                    stage = "embedding"
                    output = root / "embeddings" / key / chunked.name
                    embed.embed_chunks(chunked, output, before_request=reserve_embedding)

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
