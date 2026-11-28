"""사이렌을 적재하고 관련 법령과 사고 뉴스, 송치·기소·판결 뉴스를 처리합니다."""
import argparse
import fcntl
import json
from contextlib import contextmanager

import psycopg

from app.paths import DATA_DIR
from app.sirens.processing import validate_attempts
from app.sirens.images import process_images
from app.collectors.kosha.collector import collect_sirens
from app.ocr.pipeline import main as run_ocr
from app.db.sirens.insert import main as run_insert
from app.db.sirens.law_links import process_pending_law_links
from app.db.sirens.schema import check_database_schema
from app.db.news.siren_search import process_pending_news
from scripts.news.collect import collect_recent_news, collect_recent_verdicts


LOCK_PATH = DATA_DIR / "sirens/pipeline.lock"


@contextmanager
def pipeline_lock():
    """동시 실행으로 OCR 비용이나 DB 작업이 중복되지 않게 잠급니다"""

    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)

    with LOCK_PATH.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("사이렌 파이프라인이 이미 실행 중입니다.") from None

        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def run_pipeline(
    *,
    max_downloads: int | None = None,
    max_pages: int | None = 3,
    max_ocr: int | None = None,
    max_attempts: int = 3,
    retry_failed: bool = False,
    upload_images: bool = False,
) -> dict:
    validate_attempts(max_attempts)
    # 1. 신규 이미지를 수집하고 DB 중복 확인 상태를 검사
    collection = collect_sirens(
        max_downloads=max_downloads,
        max_pages=max_pages,
    )

    if collection.db_status != "read_only_ok":
        raise RuntimeError(
            "DB 중복 확인에 실패했습니다. DB 연결을 확인한 뒤 다시 실행하세요."
        )

    # 게시판 조회가 실패해도 이미 수집된 미처리 파일은 계속 처리
    if collection.errors or collection.failed:
        print("수집 중 일부 오류가 있습니다. 기존 대기 건의 처리를 이어갑니다.")

    # 2. 로컬 한국어 OCR과 GPT 구조화 결과를 파일로 저장
    ocr = run_ocr(max_images=max_ocr, max_attempts=max_attempts, retry_failed=retry_failed)

    # 3. 선택 시 기존·신규 구조화 JSON의 원본 카드를 업로드
    images = None

    if upload_images:
        images = process_images(paths=[DATA_DIR / "sirens/structured"], apply=True,
                                sync_database=False)

    # 4. 업로드 모드에서는 검증된 S3 객체 키가 없는 사고의 신규 적재를 방지
    insert_options = {"max_attempts": max_attempts, "retry_failed": retry_failed}

    if upload_images:
        insert_options["require_image_key"] = True
        insert_options["allowed_files"] = set(images["ready_files"])

    database = run_insert(**insert_options)

    try:
        law_links = process_pending_law_links()
    except (psycopg.Error, ValueError) as error:
        law_links = {"status": "partial", "errors": [{"error": type(error).__name__}]}

    try:
        news = process_pending_news()
    except (psycopg.Error, ValueError) as error:
        news = {"status": "partial", "errors": [{"error": type(error).__name__}]}

    # 사이렌을 먼저 적재하고 연결한 뒤, 사이렌에 없는 기사만 별도로 수집합니다.
    standalone_news = collect_recent_news()
    # 송치·기소·판결 기사는 원래 사고(사이렌·사고 기사)가 적재된 뒤 거꾸로 연결합니다.
    verdict_news = collect_recent_verdicts()

    has_errors = bool(
        collection.errors or collection.failed or ocr["failed"] or ocr["held"]
        or database["failed"] or database["held"] or (images and images["failed"])
        or law_links["status"] == "partial" or news["status"] == "partial"
        or standalone_news["status"] == "partial" or verdict_news["status"] == "partial"
    )

    summary = {
        "status": "partial" if has_errors else "success",
        "collection": {
            "downloaded": len(collection.downloaded),
            "failed": len(collection.failed),
            "held": len(collection.held),
            "errors": len(collection.errors),
            "has_more": collection.has_more,
        },
        "ocr": ocr,
        "database": database,
        "images": images,
        "law_links": law_links,
        "news": news,
        "standalone_news": standalone_news,
        "verdict_news": verdict_news,
    }

    if has_errors:
        print("성공한 사고는 DB에 적재했습니다. 실패·보류 건은 처리 요약과 실패 이력을 확인하세요.")
    else:
        print("사이렌 배치 실행 완료")

    print(json.dumps(summary, ensure_ascii=False, indent=2))

    return summary


def nonnegative_integer(value: str) -> int:
    number = int(value)

    if number < 0:
        raise argparse.ArgumentTypeError("0 이상의 정수를 입력하세요.")

    return number


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--max-downloads",
        type=nonnegative_integer,
        default=None,
        help="이번 실행의 신규 이미지 다운로드 한도 (기본 제한 없음, 조회만: 0)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=3,
        help="게시판 목록 조회 한도, 1~100페이지 (기본 3페이지)",
    )
    parser.add_argument(
        "--max-ocr",
        type=nonnegative_integer,
        help="이번 실행의 OCR·구조화 한도 (기본은 미처리 전체)",
    )
    parser.add_argument(
        "--max-attempts", type=int, default=3,
        help="동일 입력의 단계별 최대 실패 횟수 (기본 3회, 이후 보류)",
    )
    parser.add_argument(
        "--retry-failed", action="store_true",
        help="한도에 도달한 보류 건도 이번 실행에서 한 번 재시도",
    )
    parser.add_argument(
        "--upload-images", action="store_true",
        help="원본 카드를 S3에 업로드하고 JSON 원본이미지와 DB image_key에 객체 키로 반영",
    )
    args = parser.parse_args(argv)

    if args.max_pages is not None and not 1 <= args.max_pages <= 100:
        parser.error("목록 조회 한도는 1~100페이지여야 합니다.")

    if args.max_attempts < 1:
        parser.error("재시도 한도는 1 이상의 정수여야 합니다.")

    try:
        with pipeline_lock():
            # 유료 구조화를 시작하기 전에 공통 테이블과 연결 키를 확인
            check_database_schema()
            result = run_pipeline(
                max_downloads=args.max_downloads,
                max_pages=args.max_pages,
                max_ocr=args.max_ocr,
                max_attempts=args.max_attempts,
                retry_failed=args.retry_failed,
                upload_images=args.upload_images,
            )
    except Exception as error:
        # DB 드라이버 오류 등에 포함될 수 있는 접속 비밀정보는 출력하지 않음
        if isinstance(error, (ValueError, RuntimeError, FileNotFoundError)):
            print(f"파이프라인 중단: {error}")
        else:
            print(f"파이프라인 중단: {type(error).__name__}. 연결과 설정을 확인하세요.")

        return 1

    return 1 if result["status"] == "partial" else 0


if __name__ == "__main__":
    raise SystemExit(main())
