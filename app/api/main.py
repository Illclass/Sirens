"""서버 테스트용 FastAPI 앱(깡통)입니다. 헬스체크와 DB에 적재된 일일 리포트 조회만 제공합니다.

실행: uvicorn app.api.main:app --host 0.0.0.0 --port 8000 --proxy-headers
문서: /ai/docs (Swagger UI)

- 모든 경로는 infra/k8s/ingress.yaml의 /ai Prefix 라우팅에 맞춰 /ai 아래로 제공합니다.
- 모든 경로는 읽기 전용입니다. 리포트 생성(run_daily)처럼 오래 걸리는 작업은 기존 크론잡이 맡습니다.
- 리포트는 report 테이블을 읽습니다(app/reports/store.py가 적재하는 형식). 전사는 DAILY(domain_code 없음),
  분야는 CUSTOM(domain_code=M1~M7) 행이고, body_paragraphs에는 '먼저 확인'(LEAD), '최근 동향'(SECTION),
  리포트 항목(근거 ID가 있는 SECTION·OTHER) 블록이 섞여 있습니다.
"""
import json
from collections import Counter
from datetime import date
import logging
from prometheus_fastapi_instrumentator import Instrumentator
import psycopg
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse

from app.api.db import get_connection
from app.api.logging_config import setup_logging
from app.api.schemas import ERRORS, NOT_FOUND, DailyReportSummary, DomainReport, HealthResponse
from app.paths import PROJECT_ROOT


API_PREFIX = "/ai"
ROUTING_FILE = PROJECT_ROOT / "app" / "reports" / "routing.json"
DOMAINS = tuple(json.loads(ROUTING_FILE.read_text(encoding="utf-8"))["domains"])

setup_logging()
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Sirens AI API",
    version="0.1.0",
    description="안전보건 일일 리포트 조회용 테스트 API(읽기 전용)",
    docs_url=f"{API_PREFIX}/docs",
    redoc_url=f"{API_PREFIX}/redoc",
    openapi_url=f"{API_PREFIX}/openapi.json",
)
router = APIRouter(prefix=API_PREFIX)


@app.exception_handler(psycopg.Error)
def database_unavailable(request, error):
    """DB 연결·조회 실패는 어느 경로에서든 503으로 돌려줍니다(오류 종류만 알리고 접속 정보는 감춤)."""

    logger.error("Database unavailable on %s: %s", request.url.path, type(error).__name__)
    return JSONResponse(status_code=503, content={"status": "error", "error": type(error).__name__})

@app.get("/", include_in_schema=False)
@app.get(API_PREFIX, include_in_schema=False)
@app.get(f"{API_PREFIX}/", include_in_schema=False)
def root():
    """주소만 열었을 때 API 문서(스웨거)로 보냅니다."""

    return RedirectResponse(f"{API_PREFIX}/docs")


@router.get("/health", tags=["health"], response_model=HealthResponse)
def health():
    """프로세스가 살아 있는지만 확인합니다(DB를 보지 않음). 쿠버네티스 livenessProbe용."""

    return {"status": "ok"}


@router.get("/health/db", tags=["health"], response_model=HealthResponse, responses=ERRORS)
def health_db(connection=Depends(get_connection)):
    """DB에 연결해 SELECT 1을 실행합니다. 쿠버네티스 readinessProbe용. 실패하면 503입니다."""

    connection.execute("SELECT 1").fetchone()
    return {"status": "ok"}


GROUP_ORDER = {"primary": 0, "references": 1}


def _report(connection, report_date, domain=None):
    """report_date의 리포트 한 건. domain이 없으면 DAILY(전사), 있으면 그 분야의 CUSTOM 리포트입니다.

    report_date가 없으면 가장 최근 날짜입니다. 없으면 None을 돌려줍니다.
    """

    row = connection.execute(
        """
        SELECT report_id, report_date, title, headline, summary, body_paragraphs
        FROM public.report
        WHERE report_type = %s AND domain_code IS NOT DISTINCT FROM %s AND (%s::date IS NULL OR report_date = %s)
        ORDER BY report_date DESC, report_id DESC
        LIMIT 1
        """,
        ("CUSTOM" if domain else "DAILY", domain, report_date, report_date),
    ).fetchone()

    if row is None:
        return None

    report_id, day, title, headline, summary, blocks = row
    return {"report_id": report_id, "report_date": day, "title": title, "headline": headline,
            "summary": summary, "blocks": blocks or []}


def _items(blocks, domain=None):
    """본문 블록 중 리포트 항목(근거 ID가 있는 블록). 주 담당 → 참조 순이고 검토 후보는 뺍니다."""

    items = [block for block in blocks if block.get("evidence_id") and block.get("group") in GROUP_ORDER
             and (domain is None or block.get("domain") == domain)]
    return sorted(items, key=lambda block: GROUP_ORDER[block["group"]])


def _trends(blocks, prefix=""):
    """'최근 동향' 블록(항목이 아닌 SECTION 블록). prefix가 있으면 그 분야 것만 고르고 제목에서 분야를 뺍니다."""

    found = []

    for block in blocks:
        if block.get("evidence_id") or block.get("kind") != "SECTION" or not block.get("title", "").startswith(prefix):
            continue

        found.append({"title": block["title"][len(prefix):].strip(), "body": block.get("body") or ""})

    return found


@router.get("/reports/daily", tags=["reports"], response_model=DailyReportSummary, responses={**NOT_FOUND, **ERRORS})
def daily_report(date: date | None = None, connection=Depends(get_connection)):
    """전사 일일 리포트 요약: 제목, 분야별 항목 수(검토 후보 제외), '먼저 확인', 분야별 최근 동향.
    date를 생략하면 가장 최근 리포트입니다."""

    report = _report(connection, date)

    if report is None:
        raise HTTPException(status_code=404, detail="해당 날짜의 일일 리포트가 없습니다.")

    blocks = report.pop("blocks")
    counts = Counter(item["domain"] for item in _items(blocks))
    return {**report, "domains": {domain: counts.get(domain, 0) for domain in DOMAINS}, "trends": _trends(blocks)}


@router.get("/reports/daily/{report_date}/{domain}", tags=["reports"], response_model=DomainReport,
            responses={**NOT_FOUND, **ERRORS})
def daily_domain_report(report_date: date, domain: str, connection=Depends(get_connection)):
    """한 분야(M1~M7)의 일일 리포트. 분야별 리포트(CUSTOM)를 읽고, 없으면 전사 리포트(DAILY)에서 그 분야만 고릅니다.
    항목은 주 담당 → 참조 순이고 검토 후보는 뺍니다."""

    domain = domain.upper()

    if domain not in DOMAINS:
        raise HTTPException(status_code=404, detail=f"담당 분야는 {', '.join(DOMAINS)} 중 하나입니다.")

    report = _report(connection, report_date, domain)

    if report is not None:
        blocks = report.pop("blocks")
        return {**report, "domain": domain, "trends": _trends(blocks), "items": _items(blocks)}

    # 분야별 리포트를 따로 적재하기 전의 날짜는 전사 리포트에서 그 분야 항목과 최근 동향만 고릅니다.
    daily = _report(connection, report_date)

    if daily is None:
        raise HTTPException(status_code=404, detail="해당 날짜의 일일 리포트가 없습니다.")

    blocks = daily.pop("blocks")
    return {"report_id": daily["report_id"], "report_date": daily["report_date"], "domain": domain,
            "title": None, "headline": None, "summary": None,
            "trends": _trends(blocks, prefix=domain), "items": _items(blocks, domain)}


app.include_router(router)
# Ingress(/ai) 외부에 노출되지 않도록 루트 /metrics로만 노출해 클러스터 내부 Prometheus만 수집합니다.
Instrumentator(
    should_group_status_codes=False,
    excluded_handlers=["/metrics", f"{API_PREFIX}/health", f"{API_PREFIX}/health/db"],
).instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)