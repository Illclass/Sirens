"""서버 테스트용 FastAPI 앱(깡통)입니다. 헬스체크와 DB에 적재된 일일 리포트 조회만 제공합니다.

실행: uvicorn app.api.main:app --host 0.0.0.0 --port 8000
문서: /docs (Swagger UI)

- 모든 경로는 읽기 전용입니다. 리포트 생성(run_daily)처럼 오래 걸리는 작업은 기존 크론잡이 맡습니다.
- 리포트는 report 테이블의 DAILY 리포트(날짜당 한 건, domain_code 없음)를 읽고, 분야별 항목은
  body_paragraphs 배열의 domain 값으로 나눕니다(app/reports/store.py가 적재하는 형식).
"""
from collections import Counter
from datetime import date

import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse

from app.api.db import get_connection
from app.api.schemas import ERRORS, NOT_FOUND, DailyReportSummary, DomainReport, HealthResponse
from app.reports.evidence import load_routing


app = FastAPI(title="Sirens AI API", version="0.1.0",
              description="안전보건 일일 리포트 조회용 테스트 API(읽기 전용)")
DOMAINS = tuple(load_routing()["domains"])


@app.exception_handler(psycopg.Error)
def database_unavailable(request, error):
    """DB 연결·조회 실패는 어느 경로에서든 503으로 돌려줍니다(오류 종류만 알리고 접속 정보는 감춤)."""

    return JSONResponse(status_code=503, content={"status": "error", "error": type(error).__name__})


@app.get("/", include_in_schema=False)
def root():
    """주소만 열었을 때 API 문서(스웨거)로 보냅니다."""

    return RedirectResponse("/docs")


@app.get("/health", tags=["health"], response_model=HealthResponse)
def health():
    """프로세스가 살아 있는지만 확인합니다(DB를 보지 않음). 쿠버네티스 livenessProbe용."""

    return {"status": "ok"}


@app.get("/health/db", tags=["health"], response_model=HealthResponse, responses=ERRORS)
def health_db(connection=Depends(get_connection)):
    """DB에 연결해 SELECT 1을 실행합니다. 쿠버네티스 readinessProbe용. 실패하면 503입니다."""

    connection.execute("SELECT 1").fetchone()
    return {"status": "ok"}


def _daily_report(connection, report_date):
    """report_date의 DAILY 리포트 한 건. report_date가 없으면 가장 최근 날짜입니다."""

    row = connection.execute(
        """
        SELECT report_id, report_date, title, headline, summary, body_paragraphs
        FROM public.report
        WHERE report_type = 'DAILY' AND domain_code IS NULL AND (%s::date IS NULL OR report_date = %s)
        ORDER BY report_date DESC, report_id DESC
        LIMIT 1
        """,
        (report_date, report_date),
    ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="해당 날짜의 일일 리포트가 없습니다.")

    report_id, day, title, headline, summary, paragraphs = row
    return {"report_id": report_id, "report_date": day, "title": title, "headline": headline,
            "summary": summary, "paragraphs": paragraphs or []}


@app.get("/reports/daily", tags=["reports"], response_model=DailyReportSummary, responses={**NOT_FOUND, **ERRORS})
def daily_report(date: date | None = None, connection=Depends(get_connection)):
    """일일 리포트 요약: 제목, 분야별 항목 수(검토 후보 제외), 요약. date를 생략하면 가장 최근 리포트입니다."""

    report = _daily_report(connection, date)
    counts = Counter(paragraph.get("domain") for paragraph in report.pop("paragraphs")
                     if paragraph.get("group") != "review")
    return {**report, "domains": {domain: counts.get(domain, 0) for domain in DOMAINS}}


@app.get("/reports/daily/{report_date}/{domain}", tags=["reports"], response_model=DomainReport,
         responses={**NOT_FOUND, **ERRORS})
def daily_domain_report(report_date: date, domain: str, connection=Depends(get_connection)):
    """한 분야(M1~M7)의 리포트 항목. 주 담당·참조 순서이고, 검토 후보는 빼고 돌려줍니다."""

    domain = domain.upper()

    if domain not in DOMAINS:
        raise HTTPException(status_code=404, detail=f"담당 분야는 {', '.join(DOMAINS)} 중 하나입니다.")

    report = _daily_report(connection, report_date)
    order = {"primary": 0, "references": 1}
    items = sorted((paragraph for paragraph in report.pop("paragraphs")
                    if paragraph.get("domain") == domain and paragraph.get("group") in order),
                   key=lambda paragraph: order[paragraph["group"]])
    return {"report_id": report["report_id"], "report_date": report["report_date"], "domain": domain,
            "items": items}
