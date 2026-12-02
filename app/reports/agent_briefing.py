"""에이전트 브리핑(사고 분석 보고서 묶음, 재해 통계와 전망)을 배치에서 만들어 DAILY 본문 블록으로 남깁니다.

- 사고 보고서: 보고 대상일에 새로 게시된 사이렌 사고를 모두 씁니다(유형별 묶음 순서는 agent_cases.order_cases).
  새 사고가 없는 날은 직전 DAILY의 묶음을 그대로 다시 싣고, source_date로 언제 만든 묶음인지 남깁니다.
  다만 source_date가 보고 대상일보다 7일 넘게 지난 묶음은 싣지 않습니다(수집이 멈춰도 옛 사고가 계속 나가지 않게).
  일부 사고만 실패하면 성공한 것만 싣고, 새 사고가 모두 실패하면 직전 묶음을 다시 싣습니다.
- 재해 통계와 전망: 통계 값 지문과 발행 분기가 같으면 직전 결과를 다시 쓰고, 둘 중 하나가 바뀐 날에만 새로 씁니다.
- 같은 날 다시 실행하면 그날 파일이나 DAILY에 저장된 성공 결과를 재사용하고 실패한 것만 다시 씁니다.
- 모델 시간 초과·연결·요청 한도·서버 오류로 실패한 사고는 첫 실행이 끝난 뒤 한 번 더 씁니다(조사부터 다시).
- 날씨별 주의 사고·대비·관련 사고(AGENT_WEATHER)는 모델 없이 매일 새로 만들고, 실패하면 직전 블록을 다시 싣습니다.
- 새로 쓴 사고 보고서마다 아카이빙 '핵심 분석'용 세 줄 요약(archive)을 코드로 만들어 둡니다(같은 작업 사고 수,
  재해조사 반복 원인, 관련 법령). 홈 보고서 문장을 옮기지 않고 숫자와 조문 이름만 씁니다.
- 블록에는 evidence_id가 없어 과거 리포트 조회(history)·브리핑 소식 집계(home_summary)에 섞이지 않습니다.
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, time, timedelta

from openai import APIConnectionError, InternalServerError, RateLimitError

from app.reports.agent_cases import load_new_sirens, order_cases
from app.reports.agent_illustrations import illustration_fields, refresh_illustration
from app.reports.agent_statistics import build_statistics, load_rows
from app.reports.agent_weather import WEATHER_KIND, WEATHER_VERSION, build_weather_guide

AGENT_FILE = "agent_briefing.json"
CASES_KIND = "AGENT_CASES"
OVERVIEW_KIND = "AGENT_OVERVIEW"
AGENT_VERSION = 1
# 직전 묶음을 다시 싣는 기한입니다. 주말·연휴처럼 사이렌이 며칠 안 올라오는 날은 넘기고, 수집이 멈추면 일주일 안에 비웁니다.
MAX_REUSE_DAYS = 7
# 직전 블록을 찾는 기간입니다(통계 분석이 같은 분기 안에서 재사용되는 최대 기간보다 조금 길게).
LOOKBACK_DAYS = 100
# 에이전트 브리핑은 부가 단계라 DB·모델·근거 검사 실패(psycopg.Error, OpenAIError, AgentModelError, CitationError,
# ValueError)뿐 아니라 예상하지 못한 오류(TypeError 등)도 그 부분만 실패로 남기고, 나머지 블록과 리포트 PDF·적재는
# 계속합니다. 실패는 오류 유형과 함께 errors에 남습니다.
AGENT_ERRORS = (Exception,)
# 다시 부르면 풀릴 수 있는 모델 오류입니다(APITimeoutError는 APIConnectionError의 하위 유형).
TRANSIENT_ERRORS = (APIConnectionError, RateLimitError, InternalServerError)
CASE_FIELDS = ("siren_id", "title", "accident_type", "official_type", "accident_date", "accident_time", "region",
               "industry", "deaths", "injuries", "published_date")


def _plain(value):
    return value.isoformat() if isinstance(value, (date, time)) else value


def _error(error):
    return f"{type(error).__name__}: {error}"


# 통계 분석의 작성 방식(프롬프트·문체·검사)을 바꾸면 올립니다. 같은 통계·분기라도 이 값이 다르면 한 번 새로 씁니다.
# 2: 존댓말 통일
OVERVIEW_WRITER = 2


def overview_key(statistics, as_of):
    """통계 분석을 다시 쓸지 정하는 값입니다. 통계 지문, 발행 분기(다가오는 분기·올해 남은 기간 문장이 바뀜),
    작성 방식 버전(writer)입니다. writer가 없는 이전 블록은 다시 씁니다."""

    return {"fingerprint": statistics["basis"]["fingerprint"], "quarter": f"{as_of.year}-Q{(as_of.month - 1) // 3 + 1}",
            "writer": OVERVIEW_WRITER}


def load_previous_blocks(connection, as_of, *, same_day=False):
    """이전의 최신 DAILY 또는 같은 발행일의 DAILY에서 에이전트 블록을 종류별 최신 1건씩 읽습니다(최대 3행).

    이전 DAILY는 최근 LOOKBACK_DAYS일 안에서만 찾습니다. 사고 묶음은 7일, 통계 분석은 같은 분기(최대 약 92일) 안에서만
    다시 쓰므로 그보다 오래된 행은 읽을 필요가 없고, 날이 쌓여도 조회량이 늘지 않습니다.
    """

    rows = connection.execute(
        """
        SELECT DISTINCT ON (p.value->>'kind') p.value
        FROM public.report r CROSS JOIN LATERAL jsonb_array_elements(r.body_paragraphs) AS p(value)
        WHERE r.report_type = 'DAILY' AND r.domain_code IS NULL
          AND CASE WHEN %s THEN r.report_date = %s ELSE r.report_date < %s AND r.report_date >= %s END
          AND ((p.value->>'kind' IN (%s, %s) AND p.value->>'version' = %s)
               OR (p.value->>'kind' = %s AND p.value->>'version' = %s))
        ORDER BY p.value->>'kind', r.report_date DESC, r.report_id DESC
        """,
        (same_day, as_of, as_of, as_of - timedelta(days=LOOKBACK_DAYS), CASES_KIND, OVERVIEW_KIND, str(AGENT_VERSION),
         WEATHER_KIND, str(WEATHER_VERSION)),
    ).fetchall()
    found = {}

    for (block,) in rows:
        found.setdefault(block["kind"], block)

    return found


def archive_note(case, written):
    """아카이빙 '핵심 분석' 칸에 넣을 세 줄 요약입니다(모델 없음). 근거가 없는 줄은 빼고, 세 줄 다 없으면 None입니다.

    - 같은 작업 사고: 최근 1년 공개 사이렌에서 같은 작업 단어로 센 같은 유형 사고 수
    - 재해조사 반복 원인: 같은 작업 사례가 충분할 때(반복 원인 판정) 상위 요인 2개
    - 관련 법령: 보고서 '적용 법령과 책임' 칸이 인용한 조문 제목(같은 법령은 한 번만 적음)
    """

    patterns = written.get("patterns") or {}
    sirens, cases = patterns.get("sirens") or {}, patterns.get("cases") or {}
    lines = []

    if sirens.get("work_keyword") and sirens.get("same_work"):
        lines.append(f"같은 작업 사고 — 최근 1년 공개 사이렌 {sirens['work_keyword']} 관련 "
                     f"{case.get('accident_type') or ''} 사고 {sirens['same_work']}건".replace("  ", " "))

    if (cases.get("enough_for_factors") and cases.get("factor_basis") == "same_work" and cases.get("work_keyword")
            and cases.get("cause_factors")):
        top = ", ".join(f"{name} {count}건" for name, count in cases["cause_factors"][:2])
        lines.append(f"재해조사 반복 원인 — {cases['work_keyword']} 사례 {cases['same_work']}건 중 {top}")

    cited = [written["evidence"][key]["title"] for item in written["report"].get("legal", [])
             for key in item.get("evidence_ids", []) if written["evidence"].get(key, {}).get("kind") == "law_article"]
    articles, last_law = [], None

    for title in dict.fromkeys(cited):
        law, _, article = title.partition(" 제")
        articles.append(f"제{article}" if article and law == last_law else title)
        last_law = law if article else None

    if articles:
        lines.append("관련 법령 — " + ", ".join(articles))

    return "\n".join(lines) or None


# 큰 제목에서 강조할 구절: 줄표(' — ') 뒤, 없으면 마지막 쉼표(', ') 뒤입니다. 헤드라인은 '근거 — 이번 사고'나
# '공통점, 이번 사고' 모양이라 뒤쪽이 이번 사고만의 점입니다. 제목 안의 부분 문자열이 아니면 넣지 않습니다.
HEADLINE_SPLIT = re.compile(r"\s+[—–]\s+|,\s+")


def headline_highlight(text):
    """헤드라인에서 화면이 빨갛게 강조할 구절입니다. 나눌 곳이 없으면 None입니다."""

    parts = HEADLINE_SPLIT.split((text or "").strip())
    phrase = parts[-1].strip() if len(parts) > 1 else ""
    return phrase if phrase and phrase in text else None


def with_highlight(entry):
    """사고 항목의 report.headline[0]에 highlight를 붙입니다(이전에 저장한 항목을 다시 실을 때도 채움)."""

    headline = ((entry.get("report") or {}).get("headline") or [])

    if not headline or not isinstance(headline[0], dict):
        return entry

    first = {**headline[0], "highlight": headline_highlight(headline[0].get("text"))}
    return {**entry, "report": {**entry["report"], "headline": [first, *headline[1:]]}}


def case_entry(case, written):
    """사고 한 건의 화면값입니다. 패턴 계산 원본과 조사 기록은 빼고 보고서·통계 칸·인용 근거만 남깁니다.
    archive는 아카이빙 '핵심 분석'용 요약이라 화면에는 쓰지 않습니다. illustration은 사고 그림(기본 주소가 없으면 None), illustration_code는 고른 그림 이름(늘 남김)입니다."""

    return with_highlight({**{field: _plain(case.get(field)) for field in CASE_FIELDS},
                           **illustration_fields(case),
                           "headline_mode": written["headline_mode"], "report": written["report"],
                           "statistics": written["statistics"], "evidence": written["evidence"],
                           "archive": archive_note(case, written)})


def build_case_block(groups, write_case, *, target_date, saved=None, workers=3, retries=1):
    """새 사고 보고서 묶음을 만듭니다.

    입력: groups(order_cases 결과), write_case(사고 dict → build_case_report 결과), saved(같은 날 성공한 {siren_id: entry}),
          retries(일시 오류로 실패한 사고를 다시 쓰는 횟수)
    출력: (블록 또는 None, {siren_id: 오류}). 성공한 보고서가 하나도 없으면 블록은 None입니다.
    """

    saved = saved or {}
    pending = [case for group in groups for case in group["cases"]]

    def run(case):
        try:
            cached = saved.get(case["siren_id"])
            if cached is not None:
                return case, with_highlight({**cached, **illustration_fields(case)}), None
            return case, case_entry(case, write_case(case)), None
        except AGENT_ERRORS as error:
            return case, None, error

    entries, errors = {}, {}

    for attempt in range(retries + 1):
        failed = []

        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for case, entry, error in pool.map(run, pending):
                if error is None:
                    entries[case["siren_id"]] = entry
                    errors.pop(case["siren_id"], None)
                    continue

                errors[case["siren_id"]] = _error(error)

                if isinstance(error, TRANSIENT_ERRORS):
                    failed.append(case)

        if not failed:
            break

        pending = failed

    ordered = [{"accident_type": group["accident_type"], "official_type": group["official_type"],
                "cases": [entries[case["siren_id"]] for case in group["cases"] if case["siren_id"] in entries]}
               for group in groups]
    ordered = [group for group in ordered if group["cases"]]

    if not ordered:
        return None, errors

    return {"kind": CASES_KIND, "version": AGENT_VERSION, "target_date": target_date.isoformat(),
            "source_date": target_date.isoformat(), "groups": ordered}, errors


def _within_reuse(block, target_date):
    """직전 묶음의 source_date가 보고 대상일에서 MAX_REUSE_DAYS일 안인지 봅니다. 날짜를 읽을 수 없으면 싣지 않습니다."""

    try:
        made = date.fromisoformat(str(block.get("source_date")))
    except ValueError:
        return False

    return 0 <= (target_date - made).days <= MAX_REUSE_DAYS


def overview_block(overview, key, as_of):
    return {"kind": OVERVIEW_KIND, "version": AGENT_VERSION, **key, "as_of": as_of.isoformat(), **overview}


def _saved_entries(block, target_date):
    """이번 대상일로 새로 쓴 보고서만 꺼냅니다."""

    if not block or block.get("source_date") != target_date.isoformat():
        return {}

    return {case["siren_id"]: case for group in block["groups"] for case in group["cases"]}


def build_agent_briefing(connection, *, as_of, write_case, write_overview, previous_file=None, workers=3,
                         write_weather=build_weather_guide):
    """그날의 에이전트 브리핑 파일 내용을 만듭니다.

    입력: connection(읽기 전용 DB), as_of(발행일), write_case(사고 dict, statistics → 보고서),
          write_overview(statistics → build_overview 결과), previous_file(같은 날 이전 실행 결과)
    출력: {"target_date", "as_of", "blocks": {"cases": 블록|None, "overview": 블록|None},
           "sources": {"cases", "overview"}, "new_cases", "errors": {사이렌 ID 또는 "overview"|"statistics": 사유}}
          sources는 new(새로 씀)·same_day(같은 날 파일 또는 DAILY)·previous(직전 DAILY)·none입니다.
    """

    target_date = date.fromordinal(as_of.toordinal() - 1)
    same_day = previous_file if previous_file and previous_file.get("as_of") == as_of.isoformat() else None
    local_blocks = (same_day or {}).get("blocks", {})
    stored = load_previous_blocks(connection, as_of, same_day=True)
    previous = load_previous_blocks(connection, as_of)
    errors, sources = {}, {}

    try:
        statistics = build_statistics(load_rows(connection))
    except AGENT_ERRORS as error:
        statistics, errors["statistics"] = None, _error(error)

    # 재해 통계와 전망
    overview = None

    if statistics is not None:
        key = overview_key(statistics, as_of)
        candidates = (("same_day", local_blocks.get("overview")),
                      ("same_day", stored.get(OVERVIEW_KIND)),
                      ("previous", previous.get(OVERVIEW_KIND)))
        source, overview = next(((name, block) for name, block in candidates
                                 if block and all(block.get(field) == value for field, value in key.items())),
                                (None, None))

        if overview is None:
            try:
                overview, source = overview_block(write_overview(statistics), key, as_of), "new"
            except AGENT_ERRORS as error:
                errors["overview"] = _error(error)

        sources["overview"] = source or "none"

    # 같은 날 통계를 새로 쓰지 못했으면 지문이 다르더라도 직전 결과를 비우지 않고 남깁니다.
    if overview is None and previous.get(OVERVIEW_KIND):
        overview, sources["overview"] = previous[OVERVIEW_KIND], "previous"

    sources.setdefault("overview", "none")

    # 날씨별 주의 사고·대비·관련 사고(모델 없음, 매일 새로 만듦). 실패하면 직전 블록을 다시 싣습니다.
    try:
        weather, sources["weather"] = write_weather(connection, as_of), "new"
    except AGENT_ERRORS as error:
        errors["weather"] = _error(error)
        weather = stored.get(WEATHER_KIND) or previous.get(WEATHER_KIND)
        sources["weather"] = "previous" if weather else "none"

    # 사고 분석 보고서
    groups = order_cases(load_new_sirens(connection, target_date))
    saved = {**_saved_entries(stored.get(CASES_KIND), target_date),
             **_saved_entries(local_blocks.get("cases"), target_date)}
    cases, case_errors = (build_case_block(groups, lambda case: write_case(case, statistics), target_date=target_date,
                                           saved=saved, workers=workers)
                          if groups else (None, {}))
    errors.update(case_errors)
    sources["cases"] = ("same_day" if all(case["siren_id"] in saved for group in groups for case in group["cases"])
                        else "new") if cases else "none"

    if cases is None and previous.get(CASES_KIND):
        # 새 사고가 없거나 모두 실패한 날은 직전 묶음을 다시 싣습니다(source_date는 원래 만든 날 그대로).
        # 기한이 지났으면 싣지 않고 expired로 남겨, 화면은 '최근 새 사고 없음'으로 보여줍니다.
        if _within_reuse(previous[CASES_KIND], target_date):
            # 보고서는 그대로 두고 그림 주소만 지금 설정으로 다시 붙입니다(주소 설정 전에 만든 묶음도 그림이 나오게).
            reused = previous[CASES_KIND]
            cases = {**reused, "target_date": target_date.isoformat(),
                     "groups": [{**group, "cases": [with_highlight(refresh_illustration(case)) for case in group["cases"]]}
                                for group in reused["groups"]]}
            sources["cases"] = "previous"
        else:
            sources["cases"] = "expired"

    return {"target_date": target_date.isoformat(), "as_of": as_of.isoformat(),
            "blocks": {"cases": cases, "overview": overview, "weather": weather}, "sources": sources,
            "new_cases": sum(len(group["cases"]) for group in groups), "errors": errors}


def agent_blocks(result, target_date):
    """DAILY 본문에 덧붙일 블록입니다. 다른 날짜 파일이면 붙이지 않습니다."""

    if not result or result.get("target_date") != target_date:
        return []

    return [block for block in (result["blocks"].get(name) for name in ("cases", "overview", "weather")) if block]


def archive_notes(result, target_date):
    """그날 새로 쓴 사고 보고서의 아카이빙 요약 [(siren_id, 문장)]입니다. 이전 묶음을 다시 실은 날은 빈 목록입니다."""

    cases = (result or {}).get("blocks", {}).get("cases")

    if not cases or result.get("target_date") != target_date or cases.get("source_date") != target_date:
        return []

    return [(case["siren_id"], case["archive"]) for group in cases["groups"] for case in group["cases"] if case.get("archive")]


def read_agent_file(path):
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    if not isinstance(result, dict) or not isinstance(result.get("blocks"), dict):
        return None

    blocks = result["blocks"]
    for name, kind, version in (("cases", CASES_KIND, AGENT_VERSION), ("overview", OVERVIEW_KIND, AGENT_VERSION),
                                ("weather", WEATHER_KIND, WEATHER_VERSION)):
        block = blocks.get(name)
        if block is not None and (not isinstance(block, dict) or block.get("kind") != kind
                                  or block.get("version") != version):
            return None

    cases = blocks.get("cases")
    if cases is not None and (
        not isinstance(cases.get("groups"), list)
        or any(not isinstance(group, dict) or not isinstance(group.get("cases"), list)
               or any(not isinstance(case, dict) or not isinstance(case.get("siren_id"), str)
                      for case in group["cases"]) for group in cases["groups"])
    ):
        return None

    return result
