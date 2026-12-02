"""일일 근거에 배정된 사고·법령 개정 항목마다 조사 에이전트를 실행합니다.

리포트 생성과 분리된 단계입니다. 근거 JSON에서 대상을 골라 에이전트를 돌리고 결과를 파일로 남기며,
generate_daily가 이 파일을 받아 리포트 항목에 붙입니다. 한 항목의 실패는 다른 항목을 멈추지 않습니다.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import psycopg
from openai import OpenAIError

from app.agents.evidence import CitationError
from app.agents.history import domain_flow
from app.agents.incident import investigate_incident, investigate_news_incident
from app.agents.law_impact import LAW_FEEDS, analyze_law_change
from app.agents.llm import DEFAULT_MODEL, AgentModelError, make_client
from app.agents.press_impact import PRESS_FEEDS, VERDICT_FEED, analyze_press_release, analyze_verdict
from app.reports.evidence import NEWS_FEEDS


# 검토 후보는 담당이 확정되지 않은 항목이라 비용을 들여 분석하지 않습니다.
ANALYZED_SECTIONS = ("primary", "references")


def analysis_targets(payload):
    """분석할 근거 ID 목록. 본문(주 담당·참조)에 배정된 사이렌, 사이렌에 없는 독립 사고 기사, 법령·고시 개정 문서,
    고용노동부 보도자료, 판결 기사를 한 번씩, 배정 순서대로 고릅니다."""

    targets = []

    for report in payload["reports"].values():
        for section in ANALYZED_SECTIONS:
            for assignment in report.get(section, []):
                key = assignment["evidence_id"]
                record = payload["evidence"][key]

                if key not in targets and record["feed"] in ("KOSHA_SIRENS", *NEWS_FEEDS, *LAW_FEEDS, *PRESS_FEEDS, VERDICT_FEED):
                    targets.append(key)

    return targets


def _connect(database_url):
    connection = psycopg.connect(database_url, connect_timeout=5, autocommit=True)
    # 에이전트는 DB를 읽기만 합니다. 세션을 읽기 전용으로 두고, 느린 검색이 실행 전체를 붙잡지 않게 합니다.
    connection.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    connection.execute("SET statement_timeout = '30s'")
    return connection


def _run_one(key, record, database_url, model, runners, as_of):
    started = time.monotonic()

    with _connect(database_url) as connection:
        # 근거 ID가 대상을 가리킵니다: 'siren:<UUID>', 'document:<문서 ID>'.
        if record["feed"] == "KOSHA_SIRENS":
            output = runners["incident"](connection, key.removeprefix("siren:"), model=model, as_of=as_of)
        elif record["feed"] in NEWS_FEEDS:
            output = runners["news"](connection, int(key.removeprefix("document:")), model=model, as_of=as_of)
        elif record["feed"] in PRESS_FEEDS:
            output = runners["press"](connection, int(key.removeprefix("document:")), model=model, as_of=as_of)
        elif record["feed"] == VERDICT_FEED:
            output = runners["verdict"](connection, int(key.removeprefix("document:")), model=model, as_of=as_of)
        else:
            output = runners["law"](connection, int(key.removeprefix("document:")), model=model, as_of=as_of)

    return {**output, "elapsed_seconds": round(time.monotonic() - started, 1)}


def run_domain_flows(payload, *, database_url, model, flow=domain_flow):
    """분야마다 최근 동향 인사이트를 씁니다. 과거 리포트·추세가 없는 분야는 모델을 부르지 않고, 한 분야의 실패는 다른 분야를 멈추지 않습니다.

    출력: ({분야: 최근 동향}, {분야: 오류})
    """

    flows, errors = {}, {}

    with _connect(database_url) as connection, make_client(model) as client:
        for domain in payload["reports"]:
            try:
                result = flow(connection, client, model, payload, domain, payload["period"]["as_of"])
            except (psycopg.Error, OpenAIError, AgentModelError, ValueError) as error:
                errors[domain] = f"{type(error).__name__}: {error}"
                continue

            if result and result["insights"]:
                flows[domain] = result

    return flows, errors


def run_daily_analyses(payload, *, database_url, model=DEFAULT_MODEL, workers=3, limit=None, runners=None,
                       flows=True):
    """일일 근거의 대상 항목마다 에이전트를 실행합니다.

    입력: payload(collect_evidence 일일 근거), database_url, model, workers(동시 실행 수), limit(최대 대상 수),
          runners({"incident", "news", "law", "press", "verdict"} 실행 함수, 테스트 대체용)
    출력: {"model", "period", "targets", "analyses": {근거 ID: 에이전트 결과}, "errors": {근거 ID: 사유},
           "insights": {분야: 최근 동향}, "insight_errors": {분야: 사유}}
    flows=False이면 분야별 최근 동향을 만들지 않습니다.
    항목마다 별도 DB 연결을 씁니다(연결 하나를 여러 스레드가 함께 쓰지 않음).
    """

    runners = {"incident": investigate_incident, "news": investigate_news_incident, "law": analyze_law_change,
               "press": analyze_press_release, "verdict": analyze_verdict, **(runners or {})}
    targets = analysis_targets(payload)[:limit]
    analyses, errors = {}, {}
    raw_date = payload["period"].get("as_of")
    as_of = date.fromisoformat(str(raw_date)[:10]) if raw_date else None

    def run(key):
        try:
            return key, _run_one(key, payload["evidence"][key], database_url, model, runners, as_of), None
        except (psycopg.Error, OpenAIError, AgentModelError, CitationError, ValueError) as error:
            return key, None, f"{type(error).__name__}: {error}"

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for key, output, error in pool.map(run, targets):
            if error:
                errors[key] = error
            else:
                analyses[key] = output

    insights, insight_errors = {}, {}

    if flows:
        try:
            insights, insight_errors = run_domain_flows(payload, database_url=database_url, model=model)
        except (psycopg.Error, OpenAIError) as error:
            insight_errors = {"*": f"{type(error).__name__}: {error}"}

    return {"model": model, "period": payload["period"], "targets": targets, "analyses": analyses, "errors": errors,
            "insights": insights, "insight_errors": insight_errors}
