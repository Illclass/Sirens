"""Grafana Loki 수집용 배치 한 줄 JSON 로깅 및 공용 실행 래퍼입니다.

Spring 백엔드(logback-spring.xml LogstashEncoder)와 동일한 기본 필드 구조를 맞춥니다:
- timestamp (Asia/Seoul ISO-8601), level, logger_name, thread_name, message, app (+ 예외 시 stack_trace)
- LOG_FORMAT=json(K8s CronJob)일 때만 활성화되며, 로컬 실행에서는 기존 콘솔 출력을 그대로 유지합니다.
"""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import datetime
import io
import json
import logging
import os
import sys
import time
from zoneinfo import ZoneInfo


SEOUL = ZoneInfo("Asia/Seoul")
DEFAULT_APP_NAME = "safesiren-ai-batch"
LEVEL_MAP = {"WARNING": "WARN"}
MAX_LOG_ITEMS = 20
MAX_LOG_IDS = 50


def is_json_logging() -> bool:
    """컨테이너 배치용 한 줄 JSON 로깅 활성 여부."""

    return os.getenv("LOG_FORMAT", "").strip().lower() == "json"


class JsonFormatter(logging.Formatter):
    """백엔드 LogstashEncoder와 필드명을 맞춘 한 줄 JSON 포매터."""

    def __init__(self, *, app_name: str | None = None, job: str | None = None):
        super().__init__()
        self.app_name = app_name or os.getenv("APP_NAME", DEFAULT_APP_NAME)
        self.job = job

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=SEOUL).isoformat(timespec="milliseconds"),
            "level": LEVEL_MAP.get(record.levelname, record.levelname),
            "logger_name": record.name,
            "thread_name": record.threadName,
            "message": record.getMessage(),
            "app": self.app_name,
        }

        if self.job:
            payload["job"] = self.job

        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(extra)

        if record.exc_info:
            payload["stack_trace"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_batch_logging(name: str, *, job: str | None = None, stream=None) -> logging.Logger:
    """배치 엔트리포인트용 JSON 로거를 초기화합니다.

    quiet_stdio() 진입 전에 호출해 원본 stdout 스트림을 잡아 두어야 하위 print 억제와 분리됩니다.
    """

    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(JsonFormatter(job=job))

    logger = logging.getLogger(name)
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return logger


def log_event(logger: logging.Logger, level: int, message: str, **fields) -> None:
    """구조화 필드를 포함한 한 줄 JSON 로그를 남깁니다."""

    logger.log(level, message, extra={"extra_fields": fields})


class _StderrToLogWriter:
    """하위 스크립트가 stderr에 쓴 경고/오류만 WARN JSON 로그로 변환합니다."""

    def __init__(self, logger: logging.Logger):
        self._logger = logger
        self._buffer = ""

    def write(self, text: str) -> int:
        if not text:
            return 0

        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            self._emit(line)
        return len(text)

    def flush(self) -> None:
        if self._buffer:
            self._emit(self._buffer)
            self._buffer = ""

    def isatty(self) -> bool:
        return False

    def _emit(self, line: str) -> None:
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("참고:"):
            return
        log_event(self._logger, logging.WARNING, cleaned)


@contextmanager
def quiet_stdio(logger: logging.Logger):
    """LOG_FORMAT=json일 때 하위 모듈의 반복 print() 노이즈를 억제합니다."""

    if not is_json_logging():
        yield
        return

    stderr_writer = _StderrToLogWriter(logger)
    with redirect_stdout(io.StringIO()), redirect_stderr(stderr_writer):
        try:
            yield
        finally:
            stderr_writer.flush()


def compact_siren_summary(summary: dict) -> dict:
    """사이렌 배치 결과를 Loki 한 줄 요약용 counts·errors 구조로 압축합니다."""

    collection = summary.get("collection") or {}
    ocr = summary.get("ocr") or {}
    images = summary.get("images") or {}
    database = summary.get("database") or {}
    law_links = summary.get("law_links") or {}
    news = summary.get("news") or {}
    standalone = (summary.get("standalone_news") or {}).get("collection") or {}
    verdicts = (summary.get("verdict_news") or {}).get("collection") or {}

    counts = {
        "collected": collection.get("downloaded", 0),
        "collection_failed": collection.get("failed", 0),
        "collection_held": collection.get("held", 0),
        "collection_errors": collection.get("errors", 0),
        "ocr_succeeded": ocr.get("succeeded", 0),
        "ocr_failed": ocr.get("failed", 0),
        "ocr_held": ocr.get("held", 0),
        "images_uploaded": images.get("uploaded", 0),
        "images_reused": images.get("reused", 0),
        "images_failed": images.get("failed", 0),
        "db_inserted": database.get("inserted", 0),
        "db_failed": database.get("failed", 0),
        "db_held": database.get("held", 0),
        "law_links_completed": law_links.get("completed", 0),
        "siren_news_linked": news.get("linked", 0),
        "standalone_news_saved": len(standalone.get("saved", ())),
        "verdict_news_saved": len(verdicts.get("saved", ())),
    }

    errors = []
    for stage, section in (
        ("ocr", ocr),
        ("images", images),
        ("database", database),
        ("law_links", law_links),
        ("news", news),
        ("standalone_news", standalone),
        ("verdict_news", verdicts),
    ):
        for item in section.get("errors", ()):
            errors.append({"stage": stage, **(item if isinstance(item, dict) else {"error": str(item)})})

    return {
        "status": summary.get("status", "success"),
        "counts": counts,
        "errors": errors[:MAX_LOG_ITEMS],
        "errors_total": len(errors),
    }


def compact_moel_summary(source: str, result: dict) -> dict:
    """MOEL 소스별 결과에서 skipped 개별 목록을 제거하고 핵심 건수·오류만 남깁니다."""

    collection = result.get("collection")
    failed = int(result.get("failed", 0))
    pending = int(result.get("pending", 0))
    skipped = int(result.get("skipped", 0))
    completed = int(result.get("completed", 0))

    if isinstance(collection, dict):
        collection_failed = bool(collection.get("failed"))
        collection_summary = {
            key: collection[key]
            for key in ("mode", "discovered", "collected", "skipped", "failed", "error")
            if key in collection
        }
    else:
        collection_failed = collection not in (None, 0)
        collection_summary = {"exit_code": collection} if collection is not None else None

    status = result.get("status") or ("partial" if (failed or pending or collection_failed) else "success")

    completed_ids = []
    errors = list(result.get("errors", ()))

    for doc in result.get("documents", ()):
        if not isinstance(doc, dict):
            continue
        doc_status = doc.get("status", "completed")
        doc_id = doc.get("post_id") or doc.get("external_id")
        if doc_status == "completed" and doc_id is not None:
            completed_ids.append(doc_id)
        elif doc_status in ("failed", "pending"):
            errors.append({
                "id": doc_id,
                "status": doc_status,
                "stage": doc.get("stage"),
                "error": doc.get("error"),
            })

    if isinstance(collection, dict) and collection.get("error"):
        errors.append({"stage": "collection", "error": collection["error"]})
    elif result.get("error"):
        errors.append({"stage": "pipeline", "error": result["error"]})

    return {
        "source": source,
        "status": status,
        "collection": collection_summary,
        "completed": completed,
        "skipped": skipped,
        "pending": pending,
        "failed": failed,
        "completed_ids": completed_ids[:MAX_LOG_IDS],
        "errors": errors[:MAX_LOG_ITEMS],
        "errors_total": len(errors),
    }


SAFE_DAILY_STEP_KEYS = frozenset({
    "status",
    "seconds",
    "exit_code",
    "targets",
    "completed",
    "errors",
    "draft_failures",
    "draft_omissions",
    "issues",
    "files",
    "reason",
    "sqlstate",
    "report_id",
    "paragraphs",
    "contents",
    "assignments",
    "analyses",
})


def _extract_error_type(value) -> str | None:
    """'UniqueViolation: 상세 메시지...' 에서 예외 클래스명만 안전하게 추출합니다."""

    if not isinstance(value, str) or not value.strip():
        return None
    head = value.split(":", 1)[0].strip()
    if head and all(part.isidentifier() for part in head.split(".")):
        return head
    return "Error"


def compact_daily_report_steps(record: dict) -> dict:
    """run.json의 steps에서 경로·예외 원문을 제거하고 Loki 조회용 안전 필드만 추출합니다."""

    compact = {}
    for name, detail in (record.get("steps") or {}).items():
        if not isinstance(detail, dict):
            continue
        entry = {}
        for key, value in detail.items():
            if key not in SAFE_DAILY_STEP_KEYS:
                continue
            if key == "files":
                if isinstance(value, list):
                    entry["files"] = len(value)
                elif isinstance(value, int) and not isinstance(value, bool):
                    entry["files"] = value
            elif key == "errors":
                if isinstance(value, int) and not isinstance(value, bool):
                    entry["errors"] = value
            elif key == "sqlstate":
                if isinstance(value, str) and value.isalnum() and len(value) <= 10:
                    entry["sqlstate"] = value
            else:
                entry[key] = value

        if error_type := _extract_error_type(detail.get("error")):
            entry["error_type"] = error_type

        compact[name] = entry
    return compact


def run_siren_batch(runner, *, logger_name: str) -> int:
    """사이렌 배치를 실행하고 LOG_FORMAT=json이면 시작·완료 한 줄 JSON 요약을 남깁니다."""

    json_mode = is_json_logging()
    logger = setup_batch_logging(logger_name, job="sirens-batch") if json_mode else None
    started = time.monotonic()

    if json_mode:
        log_event(logger, logging.INFO, "사이렌 배치 시작")

    try:
        if json_mode:
            with quiet_stdio(logger):
                result = runner()
        else:
            result = runner()
    except Exception as error:
        # DB 드라이버 오류 등에 포함될 수 있는 접속 비밀정보는 출력하지 않음
        known = isinstance(error, (ValueError, RuntimeError, FileNotFoundError))
        detail = str(error) if known else type(error).__name__
        if json_mode:
            log_event(
                logger, logging.ERROR, f"사이렌 배치 중단: {detail}",
                status="failed", duration_sec=round(time.monotonic() - started, 1), error=detail,
            )
        elif known:
            print(f"파이프라인 중단: {error}")
        else:
            print(f"파이프라인 중단: {type(error).__name__}. 연결과 설정을 확인하세요.")
        return 1

    if json_mode:
        duration_sec = round(time.monotonic() - started, 1)
        compact = compact_siren_summary(result)
        counts = compact["counts"]
        level = logging.INFO if compact["status"] == "success" else logging.WARNING
        log_event(
            logger, level,
            f"사이렌 배치 완료 (status={compact['status']}, 수집={counts['collected']}, OCR={counts['ocr_succeeded']}, "
            f"적재={counts['db_inserted']}, 법령={counts['law_links_completed']}, 뉴스={counts['siren_news_linked']}, "
            f"단독={counts['standalone_news_saved']}, 판결={counts['verdict_news_saved']}, {duration_sec}s)",
            duration_sec=duration_sec,
            **compact,
        )

    return 1 if result["status"] == "partial" else 0


def run_moel_batch(pipelines, runner, *, logger_name: str) -> int:
    """MOEL 5개 소스를 순차 실행하고 LOG_FORMAT=json이면 시작·종합 완료 한 줄 JSON을 남깁니다."""

    json_mode = is_json_logging()
    logger = setup_batch_logging(logger_name, job="moel-batch") if json_mode else None
    started = time.monotonic()

    if json_mode:
        log_event(logger, logging.INFO, "MOEL 배치 시작", sources=[cmd[0] for cmd in pipelines])

    collection = {command[0]: runner(command) for command in pipelines}
    failed_sources = [name for name, code in collection.items() if code != 0]

    if json_mode:
        duration_sec = round(time.monotonic() - started, 1)
        status = "partial" if failed_sources else "success"
        level = logging.ERROR if failed_sources else logging.INFO
        log_event(
            logger, level,
            f"MOEL 배치 완료 (status={status}, 실패소스={len(failed_sources)}/{len(pipelines)}, {duration_sec}s)",
            status=status, duration_sec=duration_sec, results=collection, failed_sources=failed_sources,
        )
    else:
        print(json.dumps({"collection": collection}, ensure_ascii=False, indent=2))

    return int(any(collection.values()))


def run_moel_source(
    source: str,
    runner,
    *,
    logger_name: str,
    detail_types: tuple[type[Exception], ...] = (ValueError, RuntimeError),
    result_error_types: tuple[type[Exception], ...] = (),
    print_local_output=None,
    print_local_error=None,
    exit_code_for=None,
) -> int:
    """MOEL 개별 소스 파이프라인을 실행하고 LOG_FORMAT=json이면 한 줄 요약 로그를 남깁니다."""

    json_mode = is_json_logging()
    logger = setup_batch_logging(logger_name, job="moel-batch") if json_mode else None
    started = time.monotonic()

    try:
        if json_mode:
            with quiet_stdio(logger):
                result = runner()
        else:
            result = runner()
    except result_error_types as error:
        result = {"failed": 1, "error": str(error)}
    except Exception as error:
        if result_error_types and not json_mode:
            raise
        detail = str(error) if type(error) in detail_types else type(error).__name__
        if json_mode:
            log_event(
                logger, logging.ERROR, f"MOEL {source} 중단: {detail}",
                source=source, status="failed", duration_sec=round(time.monotonic() - started, 1), error=detail,
            )
        elif print_local_error is not None:
            print_local_error(detail)
        else:
            print(json.dumps({"error": detail}, ensure_ascii=False))
        return 1

    if json_mode:
        duration_sec = round(time.monotonic() - started, 1)
        summary = compact_moel_summary(source, result)
        level = logging.INFO if summary["status"] == "success" else logging.WARNING
        log_event(
            logger, level,
            f"MOEL {source} 완료 (status={summary['status']}, 신규={summary['completed']}, "
            f"건너뜀={summary['skipped']}, 대기={summary['pending']}, 실패={summary['failed']}, {duration_sec}s)",
            duration_sec=duration_sec, **summary,
        )
    elif print_local_output is not None:
        print_local_output(result)

    if exit_code_for is not None:
        return exit_code_for(result)
    return int(result.get("status", "success") != "success" or result.get("failed", 0) > 0)

def run_daily_report_batch(
    report_day: str,
    folder,
    runner,
    *,
    logger_name: str,
    pdf_requested: bool = False,
) -> int:
    """일일 리포트 배치를 실행하고 LOG_FORMAT=json이면 시작·완료(run.json 단계 요약) 한 줄 JSON을 남깁니다."""

    json_mode = is_json_logging()
    logger = setup_batch_logging(logger_name, job="daily-report") if json_mode else None
    started = time.monotonic()

    if json_mode:
        log_event(logger, logging.INFO, f"일일 리포트 배치 시작 (date={report_day})", report_date=report_day)

    try:
        if json_mode:
            with quiet_stdio(logger):
                code = runner()
        else:
            return runner()
    except BlockingIOError:
        if json_mode:
            log_event(
                logger, logging.ERROR, "같은 날짜의 리포트가 이미 실행 중입니다.",
                report_date=report_day, status="failed", duration_sec=round(time.monotonic() - started, 1),
            )
        else:
            print("같은 날짜의 리포트가 이미 실행 중입니다.", file=sys.stderr)
        return 1
    except Exception as error:
        if not json_mode:
            raise
        log_event(
            logger, logging.ERROR, f"일일 리포트 배치 중단: {type(error).__name__}",
            report_date=report_day, status="failed", duration_sec=round(time.monotonic() - started, 1),
            error_type=type(error).__name__,
        )
        return 1

    duration_sec = round(time.monotonic() - started, 1)
    run_path = folder / "run.json"
    try:
        record = json.loads(run_path.read_text(encoding="utf-8")) if run_path.exists() else {}
    except (OSError, ValueError):
        record = {}
    steps = compact_daily_report_steps(record)

    pdf_step = steps.get("pdf") or {}
    publish_step = steps.get("publish") or {}
    pdf_status = pdf_step.get("status", "none")
    publish_status = publish_step.get("status", "none")
    pdf_files = pdf_step.get("files")
    published_files = publish_step.get("files")

    fatal = any((steps.get(step) or {}).get("status") == "failed" for step in ("evidence", "report", "store"))
    pdf_missing = pdf_requested and pdf_status not in ("done", "reused")
    has_warning = code != 0 or pdf_missing or any(
        (detail or {}).get("status") in ("failed", "deferred") for detail in steps.values()
    )

    if fatal:
        status, level = "failed", logging.ERROR
    elif has_warning:
        status, level = "partial", logging.WARNING
    else:
        status, level = "success", logging.INFO

    store_status = (steps.get("store") or {}).get("status", "none")
    pdf_label = f"{pdf_files}건({pdf_status})" if pdf_files is not None else pdf_status
    publish_label = f"{published_files}건({publish_status})" if published_files is not None else publish_status
    log_event(
        logger, level,
        f"일일 리포트 배치 완료 (date={report_day}, status={status}, store={store_status}, "
        f"pdf={pdf_label}, publish={publish_label}, {duration_sec}s)",
        report_date=report_day,
        status=status,
        duration_sec=duration_sec,
        exit_code=code,
        pdf_status=pdf_status,
        pdf_files=pdf_files,
        publish_status=publish_status,
        published_files=published_files,
        steps=steps,
    )
    return code