"""Grafana Loki 수집용 한 줄 JSON 로깅 설정입니다.

백엔드(logback-spring.xml LogstashEncoder)와 동일한 필드 구조를 맞춥니다:
- timestamp (Asia/Seoul ISO-8601), level, logger_name, thread_name, message, app (+ 예외 시 stack_trace)
- LOG_FORMAT=json(컨테이너 기본값)이면 stdout에 한 줄 JSON을 출력하고, 로컬에서는 기본 콘솔 로그를 유지합니다.
- 정상(200) 헬스체크(/ai/health, /ai/health/db)와 /metrics 스크랩 액세스 로그는 제외해 Loki 노이즈를 줄입니다.
"""
import json
import logging
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo


SEOUL = ZoneInfo("Asia/Seoul")
DEFAULT_APP_NAME = "safesiren-ai-api"
QUIET_PROBE_PATHS = frozenset({"/ai/health", "/ai/health/db", "/metrics"})
LEVEL_MAP = {"WARNING": "WARN"}


class QuietProbeFilter(logging.Filter):
    """정상(200) 헬스체크·메트릭 수집 액세스 로그만 제외합니다(503 등 오류는 그대로 기록)."""

    def filter(self, record):
        if record.name != "uvicorn.access":
            return True

        if isinstance(record.args, tuple) and len(record.args) >= 5:
            path = str(record.args[2]).split("?", 1)[0]
            status = record.args[4]
            if path in QUIET_PROBE_PATHS and status == 200:
                return False

        return True


class JsonFormatter(logging.Formatter):
    """백엔드 LogstashEncoder와 필드명을 맞춘 한 줄 JSON 포매터."""

    def __init__(self, app_name=None):
        super().__init__()
        self.app_name = app_name or os.getenv("APP_NAME", DEFAULT_APP_NAME)

    def format(self, record):
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=SEOUL).isoformat(timespec="milliseconds"),
            "level": LEVEL_MAP.get(record.levelname, record.levelname),
            "logger_name": record.name,
            "thread_name": record.threadName,
            "message": record.getMessage(),
            "app": self.app_name,
        }

        if record.exc_info:
            payload["stack_trace"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False)


def setup_logging(*, force_json=False):
    """LOG_FORMAT=json일 때 루트 및 uvicorn 로거를 Loki용 한 줄 JSON 출력으로 통일합니다."""

    use_json = force_json or os.getenv("LOG_FORMAT", "").lower() == "json"

    if not use_json:
        return

    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(QuietProbeFilter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)

    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
        logger.setLevel(level)