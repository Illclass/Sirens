"""보도자료 수집 → 구조화 → 청킹 → 임베딩 → DB 적재를 실행"""
import argparse
import json
from datetime import date
from pathlib import Path

from app.collectors.moel.state import collection_lock, load_state, save_state
from app.db.moel.schema import check_database
from app.db.moel.source import get_connection, validate_attachment
from app.paths import DATA_DIR
from scripts.moel.press import collect, structure, chunk, embed, load
from app.logging_config import run_moel_source

STATE_PATH = DATA_DIR / "moel/press/pipeline/state.json"
LOCK_PATH = STATE_PATH.with_suffix(".lock")


def reusable_embeddings(path, chunks):
    if not path.exists():
        return False

    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        vectors = saved["embeddings"]

        if (saved.get("model") != embed.MODEL or saved.get("dimensions") != embed.DIMENSIONS
                or saved.get("chunk_count") != len(chunks)
                or [(v["chunk_id"], v["text"]) for v in vectors]
                != [(c["chunk_id"], c["text"]) for c in chunks]):
            return False

        validate_attachment({
            "external_file_key": "cache", "source_url": "cache", "embedding_model": saved["model"],
            "chunks": [{**c, "embedding": v["embedding"]} for c, v in zip(chunks, vectors)],
        })

        return True
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def run_pipeline(*, article_id=None, skip_collection=False, max_embeddings=None, force=False, connection=None, since=None):
    if max_embeddings is not None and max_embeddings < 0:
        raise ValueError("임베딩 호출 한도는 0 이상이어야 합니다.")

    if connection is None:
        with get_connection() as connection:
            return run_pipeline(article_id=article_id, skip_collection=skip_collection,
                                max_embeddings=max_embeddings, force=force, connection=connection, since=since)

    with collection_lock(LOCK_PATH):
        check_database(connection)

        state = load_state(STATE_PATH)
        # since가 있으면 과거 수집 실행이라 배치 로그에 남깁니다.
        summary = {"status": "success", **({"since": since} if since else {}), "collection": None, "completed": 0,
                   "skipped": 0, "pending": 0, "failed": 0, "embedding_calls": 0, "documents": []}

        if not skip_collection:
            summary["collection"] = collect.main(["--since", since] if since else [])

        collection_state = load_state(load.DATA_DIR / "collection/state.json")

        # 목록 수집에 실패해도 이전 실행의 미처리 파일을 이어서 처리
        for document_id, raw_path in load.article_paths(article_id):
            previous = state.get(document_id, {})
            revision = collection_state.get(document_id, {}).get("revision")
            changed = revision is not None and previous.get("revision") != revision

            # 완료 건은 파일을 열지 않음 수집에서 확인된 변경과 명시적 강제 실행만 예외
            if not force and previous.get("status") == "completed" and not changed:
                summary["skipped"] += 1
                summary["documents"].append({"external_id": document_id, "status": "skipped"})
                print(f"[건너뜀] {document_id} | 이미 적재 완료")
                continue

            stage = "raw"

            try:
                article = load.read_json(raw_path)

                if article.get("external_id") != document_id:
                    raise ValueError("원문 JSON의 게시물 ID가 파일 경로와 다릅니다.")

                pdfs = [a for a in article["attachments"]
                        if Path(a["original_filename"]).suffix.lower() == ".pdf"]

                for attachment in pdfs:
                    file_id = attachment["external_file_key"]

                    if not isinstance(file_id, str) or not file_id.isdigit():
                        raise ValueError("첨부파일 ID가 올바르지 않습니다.")

                    stage = "structure"
                    source = load.attachment_source(article, attachment)

                    if not source.is_file():
                        raise load.PendingDocument(f"PDF 대기: {source}")

                    if not load.is_valid_file(source):
                        raise ValueError("원본 PDF 검증 실패")

                    structured_path = structure.process_pdf(source)

                    stage = "chunk"
                    chunk_path = chunk.process_document(structured_path, article)
                    chunks = load.read_json(chunk_path)["chunks"]

                    stage = "embedding"
                    output = load.DATA_DIR / "embeddings" / document_id / f"{file_id}.json"

                    if not reusable_embeddings(output, chunks):
                        if max_embeddings is not None and summary["embedding_calls"] >= max_embeddings:
                            raise load.PendingDocument("임베딩 호출 한도에 도달했습니다.")

                        if output.exists():
                            chunk.preserve_file(output)

                        summary["embedding_calls"] += 1
                        embed.embed_chunks(chunk_path, output)

                stage = "database"
                result = load.load_article(raw_path, connection=connection)
                record = {"external_id": document_id, "status": "completed", "stage": stage,
                          "revision": revision, **result}
                summary["completed"] += 1
                print(f"[완료] {document_id} | 청크 {result['chunk_count']}개")
            except Exception as error:
                status = "pending" if isinstance(error, load.PendingDocument) else "failed"
                summary[status] += 1
                message = str(error) if isinstance(error, (load.PendingDocument, ValueError, KeyError)) else type(error).__name__
                record = {"external_id": document_id, "status": status, "stage": stage, "error": message}
                print(f"[{status}] {document_id} | {stage}: {message}")

            state[document_id] = record
            save_state(STATE_PATH, state)
            summary["documents"].append(record)

        if summary["pending"] or summary["failed"] or summary["collection"] not in (None, 0):
            summary["status"] = "partial"

        print(json.dumps(summary, ensure_ascii=False, indent=2))

        return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("article_id", nargs="?", help="생략하면 기존 대기 건까지 모두 처리")
    parser.add_argument("--skip-collection", action="store_true", help="수집 없이 저장된 자료부터 처리")
    parser.add_argument("--max-embeddings", type=int, help="임베딩 API 호출 한도, 0이면 캐시만 사용")
    parser.add_argument("--force", action="store_true", help="완료 건도 명시적으로 재검증·재적재")
    parser.add_argument("--since", type=lambda value: date.fromisoformat(value).isoformat(),
                        help="과거 수집: 이 날짜(YYYY-MM-DD) 글까지 목록을 내려가며 받지 않은 글을 받습니다")

    args = parser.parse_args(argv)

    return run_moel_source(
        "press",
        lambda: run_pipeline(article_id=args.article_id, skip_collection=args.skip_collection,
                             max_embeddings=args.max_embeddings, force=args.force, since=args.since),
        logger_name=__name__,
        detail_types=(),
        print_local_error=lambda detail: print("파이프라인 중단:", detail),
        exit_code_for=lambda result: 0 if result["status"] == "success" else 1,
    )


if __name__ == "__main__":
    raise SystemExit(main())
