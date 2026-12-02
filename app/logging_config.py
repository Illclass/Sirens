"""Grafana Loki 수집용 배치 한 줄 JSON 로깅 및 공용 실행 래퍼입니다.

Spring 백엔드(logback-spring.xml LogstashEncoder)와 동일한 기본 필드 구조를 맞춥니다:
- timestamp (Asia/Seoul ISO-8601), level, logger_name, thread_name, message, app (+ 예외 시 오류 유형과 코드)
- LOG_FORMAT=json(K8s CronJob)일 때만 활성화되며, 로컬 실행에서는 기존 콘솔 출력을 그대로 유지합니다.
- 예외 원문(DB 행 값·파일 경로·외부 응답)은 내보내지 않고 safe_error()로 안내 문구·예외 유형·오류 코드만 남깁니다.
"""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import datetime
import io
import json
import logging
import os
import re
import sys
import time
from zoneinfo import ZoneInfo


SEOUL = ZoneInfo("Asia/Seoul")
DEFAULT_APP_NAME = "safesiren-ai-batch"
LEVEL_MAP = {"WARNING": "WARN"}
MAX_LOG_ITEMS = 20
MAX_LOG_IDS = 50
_CAMEL_TYPE = r"[A-Z][A-Za-z0-9_]*[a-z][A-Za-z0-9_]*"
_QUALIFIED_TYPE = rf"(?:[a-z_][a-z0-9_]*\.)*{_CAMEL_TYPE}(?:\.{_CAMEL_TYPE})*"
_LEADING_TYPE = re.compile(rf"^({_QUALIFIED_TYPE})\s*:")
# "DB 근거 조회 실패 (UndefinedTable, 42P01)"처럼 문구 뒤에 (유형, SQLSTATE)만 붙은 줄
_TYPE_AND_SQLSTATE = re.compile(rf"^[^():]*\(\s*({_QUALIFIED_TYPE})\s*,\s*([0-9A-Z]{{5}})\s*\)\s*$")
# "(UndefinedTable)", "(HomeSummaryError: ...)", "(APIStatusError, HTTP=503)" 등 괄호 첫 토큰의 예외 유형
_PAREN_TYPE = re.compile(rf"\(\s*({_QUALIFIED_TYPE})\s*(?:[:,)]|$)")
_BARE_TYPE = re.compile(rf"({_QUALIFIED_TYPE})")
_HTTP_STATUS = re.compile(r"\b(?:HTTP[= ]|Error code:\s*)(\d{3})\b")
_EXIT_CODE = re.compile(r"\bexit_code=(-?\d{1,10})\b")
_SQLSTATE_VALUE = re.compile(r"[0-9A-Z]{5}")

# 원문을 잘라 쓰지 않습니다. 배치에서 쓰는 고정 문구만 다시 출력합니다.
_LOG_SUMMARIES = (
    "사이렌 파이프라인이 이미 실행 중입니다.",
    "PDF 대기",
    "DB 근거 조회 실패",
    "리포트 DB 적재 실패",
    "OpenAI 호출 실패",
    "PDF 생성 실패",
    "초안 검증에 실패했습니다.",
    "리포트 생성 실패",
    "근거 JSON 읽기 실패",
    "분석 JSON 저장 실패",
    "리포트 PDF 발행 실패",
    "복구한 분석을 리포트에 붙이지 못했습니다.",
    "홈 AI 요약 문장을 만들지 못했습니다. 원문 문장으로 대체합니다.",
    "홈 AI 요약 실패",
    "분야별 소식 요약을 만들지 못했습니다. 다음 실행에서 다시 시도합니다.",
    "에이전트 브리핑 일부를 만들지 못했습니다.",
    "오늘 기상청 예보를 받지 못했습니다.",
    "크롬을 찾지 못해 PDF를 만들지 않았습니다.",
    "크롬을 찾지 못했습니다(REPORT_CHROME_PATH)",
    "--no-analysis",
    "--pdf 없음",
    "--store 없음",
    "심층 분석 또는 최근 동향 미완료",
    "Creating model",
    "[Errno 2] No such file",
)
_TEXT_ERROR_TYPES = frozenset({
    "AgentModelError", "APIConnectionError", "APIError", "APIStatusError", "APITimeoutError",
    "AuthenticationError", "BadRequestError", "CitationError", "ConnectionError", "ConnectTimeout", "HTTPError",
    "ReadTimeout", "SSLError", "Timeout", "BotoCoreError", "CalledProcessError", "CheckViolation",
    "ClientError", "CollectionError", "DataError", "DraftError", "Error", "FileDataError",
    "FileNotFoundError", "ForeignKeyViolation", "HomeSummaryError", "IntegrityError",
    "InternalServerError", "JSONDecodeError", "KeyError", "NotNullViolation", "OpenAIError",
    "OperationalError", "OSError", "PendingDocument", "PermissionError", "RateLimitError",
    "RuntimeError", "SubprocessError", "TimeoutExpired", "TypeError", "UndefinedColumn",
    "UndefinedTable", "UniqueViolation", "ValidationError", "ValueError",
})
_ERROR_ITEM_KEYS = ("id", "post_id", "file_id", "file", "image", "siren_id", "document_id", "stage", "status")


def is_json_logging() -> bool:
    """컨테이너 배치용 한 줄 JSON 로깅 활성 여부."""

    return os.getenv("LOG_FORMAT", "").strip().lower() == "json"


def _safe_summary(text: str) -> str | None:
    for summary in _LOG_SUMMARIES:
        if text == summary or text.startswith((f"{summary} (", f"{summary}:")):
            return summary
    if re.match(r"^[A-Z][0-9]+ (?:siren|news|law):[A-Za-z0-9-]+ 항목은 초안 검증에 실패했습니다\.", text):
        return "초안 검증에 실패했습니다."
    return None


def safe_error(value) -> dict:
    """예외 유형과 오류 코드, 코드에서 정한 안내 문구만 외부 로그에 남깁니다."""

    if value is None or value == "":
        return {}

    if isinstance(value, BaseException):
        fields = {"error_type": type(value).__name__}
        summary = _safe_summary(str(value).strip())
        if not summary and isinstance(value, OSError) and isinstance(value.errno, int):
            summary = os.strerror(value.errno)
        sqlstate = getattr(value, "sqlstate", None)
        status = getattr(value, "status_code", None)
        exit_code = getattr(value, "returncode", None)
    else:
        text = str(value).strip().splitlines()
        if not text:
            return {}
        text = text[0]
        fields = {}
        pair = _TYPE_AND_SQLSTATE.match(text)
        match = _LEADING_TYPE.match(text) or pair or _PAREN_TYPE.search(text) or _BARE_TYPE.fullmatch(text)
        if match:
            name = match.group(1).rsplit(".", 1)[-1]
            if name in _TEXT_ERROR_TYPES:
                fields["error_type"] = name
        summary = _safe_summary(text)
        sqlstate = pair.group(2) if pair else None
        http = _HTTP_STATUS.search(text)
        status = int(http.group(1)) if http else None
        code_match = _EXIT_CODE.search(text)
        exit_code = int(code_match.group(1)) if code_match else None

    if summary:
        fields["error"] = summary
    if isinstance(sqlstate, str) and _SQLSTATE_VALUE.fullmatch(sqlstate):
        fields["sqlstate"] = sqlstate
    if isinstance(status, int) and not isinstance(status, bool):
        fields["http_status"] = status
    if isinstance(exit_code, int) and not isinstance(exit_code, bool):
        fields["exit_code"] = exit_code

    return fields


def safe_error_item(item) -> dict:
    """오류 목록 한 건에서 식별자·단계만 남기고 error·reason 원문은 safe_error로 요약합니다."""

    if not isinstance(item, dict):
        return safe_error(item)

    safe = {key: item[key] for key in _ERROR_ITEM_KEYS if item.get(key) is not None}

    if item.get("reason"):
        if reason := safe_error(item["reason"]).get("error"):
            safe["reason"] = reason

    for key, value in safe_error(item.get("error")).items():
        safe.setdefault(key, value)

    if isinstance(item.get("error_type"), str) and item["error_type"] in _TEXT_ERROR_TYPES:
        safe["error_type"] = item["error_type"]

    return safe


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
            payload.update(safe_error(record.exc_info[1]))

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
    """하위 스크립트가 stderr에 쓴 줄을 예외 원문 없이 JSON 로그로 옮깁니다.

    '경고:'로 시작하거나 '실패'가 들어간 줄만 WARN, 라이브러리 안내 등 나머지는 INFO로 남깁니다.
    """

    def __init__(self, logger: logging.Logger):
        self._logger = logger
        self._buffer = ""
        self._paren_depth = 0
        self._skip_continuation = False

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
        self._paren_depth = 0
        self._skip_continuation = False

    def isatty(self) -> bool:
        return False

    def _emit(self, line: str) -> None:
        cleaned = line.strip()

        # 새 경고/참고 줄이면 직전 멀티라인 예외 추적 상태를 종료합니다.
        if cleaned.startswith(("경고:", "참고:")):
            self._paren_depth = 0
            self._skip_continuation = False

        # 이전 줄의 '('가 닫히지 않았으면 멀티라인 예외의 후속 줄이므로 내보내지 않습니다.
        if self._paren_depth > 0:
            self._paren_depth = max(0, self._paren_depth + line.count("(") - line.count(")"))
            if line.rstrip().endswith(")") and not self._buffer:
                self._paren_depth = 0
            return

        if not cleaned or cleaned.startswith("참고:"):
            self._skip_continuation = False
            return

        # "리포트 생성 실패: 첫 줄\n둘째 줄"처럼 단일 write 안에 이어진 예외 후속 줄은 버립니다.
        if self._skip_continuation:
            if not self._buffer:
                self._skip_continuation = False
            return

        warning = cleaned.startswith("경고:")
        body = cleaned[len("경고:"):].strip() if warning else cleaned
        fields = safe_error(body)
        summary = fields.pop("error", None) or fields.get("error_type") or "하위 단계 메시지"
        level = logging.WARNING if warning or "실패" in cleaned else logging.INFO
        log_event(self._logger, level, f"경고: {summary}" if warning else summary, **fields)

        depth = line.count("(") - line.count(")")
        if depth > 0:
            self._paren_depth = depth
        elif level == logging.WARNING and self._buffer:
            self._skip_continuation = True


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
    for section_name, section in (
        ("ocr", ocr),
        ("images", images),
        ("database", database),
        ("law_links", law_links),
        ("news", news),
        ("standalone_news", standalone),
        ("verdict_news", verdicts),
    ):
        for item in section.get("errors", ()):
            errors.append({"section": section_name, **safe_error_item(item)})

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
            for key in ("mode", "discovered", "collected", "skipped", "failed")
            if key in collection
        }
    else:
        collection_failed = collection not in (None, 0)
        collection_summary = {"exit_code": collection} if collection is not None else None

    status = result.get("status") or ("partial" if (failed or pending or collection_failed) else "success")

    completed_ids = []
    errors = [safe_error_item(item) for item in result.get("errors", ())]

    for doc in result.get("documents", ()):
        if not isinstance(doc, dict):
            continue
        doc_status = doc.get("status", "completed")
        doc_id = doc.get("post_id") or doc.get("external_id")
        if doc_status == "completed" and doc_id is not None:
            completed_ids.append(doc_id)
        elif doc_status in ("failed", "pending"):
            errors.append(safe_error_item({
                "id": doc_id,
                "status": doc_status,
                "stage": doc.get("stage"),
                "error": doc.get("error"),
            }))

    if isinstance(collection, dict) and collection.get("error"):
        errors.append({"stage": "collection", **safe_error(collection["error"])})
    elif result.get("error"):
        errors.append({"stage": "pipeline", **safe_error(result["error"])})

    since = result.get("since")
    backfill = {"since": since} if isinstance(since, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", since) else {}

    return {
        "source": source,
        "status": status,
        **backfill,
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
    "http_status",
    "report_id",
    "paragraphs",
    "contents",
    "assignments",
    "analyses",
    "new_cases",
    "cases",
    "sources",
    "error_types",
    "archive_notes",
    "weather_today",
    "weather_checked",
    "weather_flagged",
    "weather_hazards",
    "insight",
    "sections",
    "section_error",
})
# 새 단계 필드가 가질 수 있는 값입니다. 목록 밖 값은 로그에 남기지 않습니다.
WEATHER_TODAY_VALUES = frozenset({"ok", "failed", "skipped", "previous", "none"})
WEATHER_HAZARD_CODES = frozenset({"heavy_rain", "typhoon", "wind", "heat", "heavy_snow", "cold", "thaw", "dry_fire"})
INSIGHT_KINDS = frozenset({"weekly_rise", "cluster", "link", "penalty", "season", "none"})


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
            elif key in ("errors", "http_status", "exit_code"):
                if isinstance(value, int) and not isinstance(value, bool):
                    entry[key] = value
            elif key == "sqlstate":
                if isinstance(value, str) and _SQLSTATE_VALUE.fullmatch(value):
                    entry["sqlstate"] = value
            elif key in ("new_cases", "cases", "archive_notes", "weather_checked", "weather_flagged", "sections"):
                if isinstance(value, int) and not isinstance(value, bool):
                    entry[key] = value
            elif key == "sources":
                # 에이전트 브리핑 출처는 코드가 정한 짧은 값(new·same_day·previous·expired·none)만 남깁니다.
                if isinstance(value, dict):
                    entry["sources"] = {name: source for name, source in value.items()
                                        if isinstance(name, str) and source in ("new", "same_day", "previous", "expired", "none")}
            elif key == "weather_today":
                if value in WEATHER_TODAY_VALUES:
                    entry[key] = value
            elif key == "weather_hazards":
                if isinstance(value, list):
                    entry[key] = [code for code in value if code in WEATHER_HAZARD_CODES]
            elif key == "insight":
                if value in INSIGHT_KINDS:
                    entry[key] = value
            elif key == "error_types":
                if isinstance(value, list):
                    entry["error_types"] = [name for name in value if name in _TEXT_ERROR_TYPES][:MAX_LOG_ITEMS]
            elif key == "section_error":
                # 분야별 요약 실패는 'ValueError'·'APIStatusError (HTTP 503)'처럼 유형만 남깁니다.
                error_name = str(value).split(" ", 1)[0]
                if error_name in _TEXT_ERROR_TYPES:
                    entry["section_error_type"] = error_name
            elif key == "reason":
                if isinstance(value, str) and (reason := _safe_summary(value)):
                    entry["reason"] = reason
            else:
                entry[key] = value

        # 기상청 조회 실패는 사유 문장 대신 괄호 안 예외 유형만 남깁니다.
        weather_error = safe_error(detail.get("weather_error")).get("error_type")
        if weather_error:
            entry["weather_error_type"] = weather_error

        # run.json의 error는 "유형: 원문" 형식이므로 유형·오류 코드만 꺼냅니다.
        error_fields = safe_error(detail.get("error"))
        for key in ("error_type", "sqlstate", "http_status", "exit_code"):
            if key in error_fields:
                entry.setdefault(key, error_fields[key])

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
        if json_mode:
            fields = safe_error(error)
            log_event(
                logger, logging.ERROR, f"사이렌 배치 중단: {fields.get('error') or fields['error_type']}",
                status="failed", duration_sec=round(time.monotonic() - started, 1), **fields,
            )
        # DB 드라이버 오류 등에 포함될 수 있는 접속 비밀정보는 출력하지 않음
        elif isinstance(error, (ValueError, RuntimeError, FileNotFoundError)):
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
        result = {"failed": 1, "error": error if json_mode else str(error)}
    except Exception as error:
        if result_error_types and not json_mode:
            raise
        if json_mode:
            fields = safe_error(error)
            log_event(
                logger, logging.ERROR, f"MOEL {source} 중단: {fields.get('error') or fields['error_type']}",
                source=source, status="failed", duration_sec=round(time.monotonic() - started, 1), **fields,
            )
        else:
            detail = str(error) if type(error) in detail_types else type(error).__name__
            if print_local_error is not None:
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
            **safe_error(error),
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
    # PDF를 요청했으면 실제 파일이 1개 이상 있어야 성공입니다(빈 폴더 재사용·0건 생성은 미생성).
    pdf_missing = pdf_requested and (pdf_status not in ("done", "reused") or not pdf_files)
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
    agent_status = (steps.get("agent_briefing") or {}).get("status", "none")
    pdf_label = f"{pdf_files}건({pdf_status})" if pdf_files is not None else pdf_status
    publish_label = f"{published_files}건({publish_status})" if published_files is not None else publish_status
    log_event(
        logger, level,
        f"일일 리포트 배치 완료 (date={report_day}, status={status}, store={store_status}, agent={agent_status}, "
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
