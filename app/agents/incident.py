"""중대재해 사고 심층 조사 에이전트입니다.

사이렌 사고 한 건(또는 사이렌에 없는 독립 사고 기사 한 건)을 받아, 사고마다 필요한 조사를 계획 모델이 골라 실행합니다(법령 조문, 같은 유형 재해조사
보고서, 과거 유사 사고, 재해유형 통계, 연결된 기사, 고시·보도자료). 근거가 모이면 사고 브리핑을 쓰고,
항목마다 인용 근거와 수치를 검사합니다. DB는 읽기만 합니다.
"""
from contextlib import nullcontext
from datetime import date
from typing import Literal
from uuid import UUID

from openai import OpenAIError
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from app.agents.document_tools import document_search_tool
from app.agents.evidence import Evidence
from app.agents.law_tools import find_applicable_articles, law_evidence, law_search_tool
from app.agents.llm import DEFAULT_MODEL, make_client
from app.agents.loop import Limits, llm_planner, run_research
from app.agents.tools import Tool, ToolBox, ToolContext, clip
from app.agents.history import past_reports_tool
from app.agents.trend_tools import accident_trend_tool
from app.agents.writing import write_with_evidence
from app.embeddings import embed_texts
from app.news.article_kinds import is_roundup
from app.reports.daily.similar_accidents import read_similar_accidents


STATISTIC_CATEGORIES = (
    "떨어짐", "끼임", "부딪힘", "물체에 맞음", "깔림·뒤집힘", "무너짐", "넘어짐", "산소결핍", "화학물질 누출·접촉",
    "화재·폭발·파열", "감전", "빠짐·익사", "절단·베임·찔림", "이상온도 접촉", "기타", "합계",
)
# 과거 기록으로 인정하는 근거: 과거 유사 사이렌, 재해조사 사례, 과거 리포트 항목
HISTORY_KINDS = {"similar_siren", "investigation_case", "document_chunk:siren", "past_report", "verdict"}
# 조사 대상 자신의 근거. 유사 사례 비교는 이것 말고 그 사례의 근거를 인용해야 합니다.
SUBJECT_KINDS = {"siren", "siren_prevention", "accident_news"}
CASE_TYPES = (
    "떨어짐", "깔림·뒤집힘", "끼임", "맞음", "화재·폭발", "중독", "이상온도 접촉", "부딪힘", "익사", "온열질환",
    "중독·질식", "무너짐", "감전",
)
PLAN_GOAL = """이 사고(subject)에 대해 다음을 근거로 정리할 수 있을 만큼 조사한다.
1) 사고 원인 추정의 근거 2) 적용되는 산업안전보건법령 기준 3) 과거 유사 사고·재해조사 사례와의 공통점·차이점
4) 같은 재해유형의 사망사고 통계 5) 재발 방지 포인트 6) 최근 같은 유형·작업 사고의 증감(accident_trend로 재해유형과 작업·설비 단어를 각각 확인)
7) 앞서 리포트에서 다룬 같은 회사·작업·유형 사고(past_reports로 회사명이나 작업 단어를 찾는다).
재해유형·작업·설비·장소에 맞는 조사를 고른다. 예: 질식·중독이면 밀폐공간·산소농도 측정·환기 기준과 같은 유형의
재해조사보고서, 추락이면 작업발판·안전난간·개구부 기준. 이미 근거가 충분한 항목은 다시 조사하지 않는다.
원인 추정에는 사고 설명만으로 부족하다. 같은 작업·설비·유형의 재해조사보고서에서 실제로 확인된 원인(설비 결함, 작업 방법,
작업계획·관리감독 공백 등)과 검증 기사의 작업 경위를 찾아, 이 사고에서 무엇이 빠졌을 가능성이 큰지 판단할 근거를 모은다."""
WRITE_GOAL = """사고 브리핑을 쓴다.
- overview: 공식 사고 설명(사이렌이 없는 사고는 사고 기사)으로 확인되는 사고 개요(언제·어디서·어떤 작업 중·피해) 1~2개.
- suspected_causes: 원인 추정 1개. 여러 위험 요인을 따로 늘어놓지 말고 하나의 분석으로 묶는다(3~5문장).
  ① 직접 원인(어떤 설비·작업 방법·보호구의 무엇이 빠졌거나 잘못됐을지)과 ② 그것을 허용한 작업계획·관리감독의 공백을
  한 흐름으로 잇고, ③ 그렇게 보는 근거(같은 유형 재해조사보고서에서 확인된 원인, 유사 사고, 기사 속 작업 경위, 조문이 요구하는 조치)를 대고,
  ④ 같은 작업에서 현장이 점검할 점을 행동 문장으로 끝맺는다(예: "~의 덮개 설치 여부를 점검한다").
  "~했을 가능성이 크다"처럼 추정임이 드러나게 쓰되 문장 앞에 '추정:'을 붙이지 않는다. 같은 작업의 사례에서 반복된 원인을 우선한다.
  "안전수칙 미준수", "안전관리 소홀"처럼 모든 사고에 해당하는 일반론과, "이 사고에서는 확인되지 않았다"처럼 모르는 점을 밝히는 문장은 쓰지 않는다.
- applicable_rules: 이 사고 작업에 적용되는 법령 조문. rule에 법령명과 조문 번호·제목, requirement에 그 조문이 정한 내용
  (누가 어떤 작업에서 무엇을 해야 하는지)을 조문 표현에 가깝게 1~2문장으로 쓴다(리포트에는 이 내용만 싣는다).
  relevance에는 이 사고의 어떤 작업·설비가 그 조문에 해당하는지 짧게 쓴다. 위반 여부나 현장 이행 여부는 쓰지 않는다.
  조문 근거(법령 조문 또는 법령 원문)를 반드시 인용한다.
- similar_cases: 과거 유사 사고나 재해조사 사례와 이 사고의 공통점과 차이점. 그 사례의 근거를 반드시 인용한다.
  그 사례에 송치·기소·판결 근거가 있으면 누가 어떤 혐의로 어떤 처분을 받았는지 한 줄 덧붙인다(근거에 적힌 그대로).
- statistics: 같은 재해유형 사망사고 통계(기간·범위를 함께). 통계 근거를 반드시 인용한다.
- prevention_points: 재발 방지를 위해 현장에서 확인할 점. 공식 예방대책·조문·재해조사 대책에서 고른다.
- trends: 최근 같은 유형·작업 사고의 추세 1~2개. 추세 근거의 건수와 판정(증가·감소·비슷)을 그대로 쓰고, 그 추세를 기준으로
  무엇을 조심하고 특별히 신경 써야 하는지 덧붙인다(예: "최근 30일 증가했으므로 ~ 작업 전 ~을 점검한다").
  판정이 '표본 적음'인 기간은 쓰지 않고, '증감을 판단하지 않는다'처럼 판단을 미루는 문장도 쓰지 않는다. 의미 있는 추세가 없으면
  빈 배열로 둔다. 판정을 바꾸거나 과장하지 않는다. 추세 근거를 반드시 인용한다.
- history: 이 사고와 이어지는 과거 기록(같은 사업장·작업의 과거 사고, 앞서 리포트에서 다룬 같은 유형 사고) 0~2개. 근거가 있을 때만 쓰고, '기록이 없다'는 문장은 쓰지 않는다."""


class Finding(BaseModel):
    text: str
    evidence_ids: list[str]


class RuleFinding(BaseModel):
    rule: str
    requirement: str
    relevance: str
    evidence_ids: list[str]


class CaseComparison(BaseModel):
    case: str
    common: str
    different: str
    evidence_ids: list[str]


class IncidentBriefing(BaseModel):
    overview: list[Finding]
    suspected_causes: list[Finding]
    applicable_rules: list[RuleFinding]
    similar_cases: list[CaseComparison]
    statistics: list[Finding]
    prevention_points: list[Finding]
    trends: list[Finding]
    history: list[Finding]
    gaps: list[str]


class NoArguments(BaseModel):
    pass


class CaseSearchArguments(BaseModel):
    accident_type: Literal[CASE_TYPES] | None = Field(default=None, description="재해조사보고서의 재해유형. 모르면 null")
    keywords: list[str] = Field(min_length=1, max_length=4, description="작업·설비·장소 단어(예: 저장탱크, 밀폐공간)")


class StatisticsArguments(BaseModel):
    category: Literal[STATISTIC_CATEGORIES] = Field(description="통계의 재해유형(질식은 산소결핍, 중독은 화학물질 누출·접촉)")
    scope: Literal["all", "construction", "manufacturing", "other"] = Field(default="all", description="업종 범위")


def load_siren(connection, siren_id):
    """사이렌 한 건을 조사 대상과 시작 근거로 읽습니다.

    출력: (subject dict, seed Evidence 목록). 근거는 공식 사고 설명과 공식 예방대책입니다.
    """

    row = connection.execute(
        """
        SELECT s.id, s.content_id, s.title, s.region, s.industry, s.cause_object, s.accident_date, s.accident_time,
               COALESCE((c.content_date AT TIME ZONE 'Asia/Seoul')::date, s.published_date),
               s.description, s.prevention_measures, s.source_image_url, t.name
        FROM public.sirens s LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
        LEFT JOIN public.content c ON c.content_id = s.content_id
        WHERE s.id = %s
        """,
        (siren_id,),
    ).fetchone()

    if row is None:
        raise ValueError(f"사이렌을 찾을 수 없습니다: {siren_id}")

    (key, content_id, title, region, industry, cause, day, clock, published, description, prevention, url, kind) = row
    subject = {
        "siren_id": str(key), "content_id": content_id, "title": title, "accident_type": kind, "region": region,
        "industry": industry, "cause_object": cause, "accident_date": str(day) if day else None,
        "accident_time": str(clock) if clock else None, "published_date": str(published) if published else None,
        "description": " ".join((description or "").split()),
    }
    meta = {"accident_date": subject["accident_date"], "region": region, "industry": industry,
            "accident_type": kind, "cause_object": cause}
    seed = [Evidence(evidence_id=f"siren:{key}", kind="siren", title="KOSHA 중대재해 사이렌 · 사고 개요",
                     text=subject["description"], source_url=url, metadata=meta)]
    measures = [" ".join(str(line).split()) for line in prevention or [] if str(line).strip()]

    if measures:
        seed.append(Evidence(evidence_id=f"siren:{key}:prevention", kind="siren_prevention",
                             title="KOSHA 중대재해 사이렌 · 공식 예방대책", text="\n".join(measures), source_url=url))

    return subject, seed


def load_news(connection, document_id):
    """사이렌에 없는 독립 사고 기사 한 건을 조사 대상과 시작 근거로 읽습니다.

    출력: (subject dict, seed Evidence 목록). 근거는 기사 본문이고, 사고일·지역·유형은 기사 저장 때 뽑은 값입니다.
    """

    row = connection.execute(
        """
        SELECT d.document_id, d.title, d.source_url, d.published_date, d.body_text, d.metadata->'accident_news'
        FROM public.source_document d
        WHERE d.document_id = %s AND d.metadata ? 'accident_news'
        """,
        (document_id,),
    ).fetchone()

    if row is None:
        raise ValueError(f"독립 사고 기사를 찾을 수 없습니다: {document_id}")

    key, title, url, published, body, facts = row
    facts = facts or {}
    region = " ".join(part for part in (facts.get("province"), facts.get("municipality"), facts.get("locality")) if part)
    subject = {
        "document_id": key, "title": title, "accident_type": facts.get("kind"), "region": region or None,
        "industry": None, "cause_object": None, "accident_date": facts.get("accident_date"), "accident_time": None,
        "published_date": str(published) if published else None,
        "description": " ".join((facts.get("evidence") or "").split()),
    }
    meta = {"accident_date": subject["accident_date"], "region": subject["region"], "accident_type": subject["accident_type"]}
    seed = [Evidence(evidence_id=f"news:{key}", kind="accident_news", title=f"사고 기사 · {title}",
                     text=clip(body or subject["description"], 1500), source_url=url, metadata=meta)]
    return subject, seed


def similar_accidents_tool():
    def run(arguments, context):
        subject = context.extra["subject"]
        # read_similar_accidents는 DB가 돌려준 UUID 값으로 결과를 묶으므로 같은 형식으로 넘기고 찾습니다.
        key = UUID(subject["siren_id"])
        seed = {"siren_id": key, "description": subject["description"], "region": subject["region"],
                "cause_object": subject["cause_object"], "accident_type": subject["accident_type"]}

        dates = [date.fromisoformat(str(value)[:10]) for value in
                 (context.cutoff_date(), subject.get("published_date")) if value]

        if not dates:
            return []

        before = min(dates)

        with context.connection.cursor(row_factory=dict_row) as cur:
            similar = read_similar_accidents(cur, [seed], before)

        found = [Evidence(evidence_id=f"siren:{item['siren_id']}", kind="similar_siren",
                          title=f"과거 유사 사고(사이렌) {item['accident_date']}", text=item["summary"],
                          source_url=item["source_url"], metadata={"accident_date": str(item["accident_date"])})
                 for item in similar.get(key, [])]
        return found + _verdicts_for(context.connection, [item["siren_id"] for item in similar.get(key, [])])

    return Tool("find_similar_sirens", "이 사고와 같은 재해유형·비슷한 작업의 과거 사이렌 사고를 찾는다(인자 없음). "
                                       "그 사고에 송치·기소·판결 기사가 연결돼 있으면 함께 돌려준다.",
                NoArguments, run)


def _verdicts_for(connection, siren_ids):
    """유사 사고에 연결된 송치·기소·판결 기사(VERDICT_NEWS)를 근거로 돌려줍니다. 처분 요약과 원문 대목을 함께 둡니다."""

    if not siren_ids:
        return []

    rows = connection.execute(
        """
        SELECT s.id, s.accident_date, d.document_id, d.title, d.source_url, d.summary,
               d.metadata->'verdict_news'->>'evidence'
        FROM public.sirens s
        JOIN public.content_relation r ON r.source_content_id = s.content_id AND r.relation_type = 'VERDICT_NEWS'
        JOIN public.content_document cd ON cd.content_id = r.related_content_id AND cd.item_key = 'article'
        JOIN public.source_document d ON d.document_id = cd.document_id
        WHERE s.id = ANY(%s)
        ORDER BY s.accident_date DESC, d.document_id
        """,
        (list(siren_ids),),
    ).fetchall()
    return [Evidence(evidence_id=f"verdict:{document_id}", kind="verdict",
                     title=f"과거 유사 사고({accident_date})의 송치·기소·판결 · {title}",
                     text=clip(f"{summary or ''}\n{quote or ''}", 900), source_url=url,
                     metadata={"siren_id": str(siren_id), "accident_date": str(accident_date)})
            for siren_id, accident_date, document_id, title, url, summary, quote in rows]


def _case_title(day, kind, industry):
    """재해조사 사례 이름. 예: '재해조사보고서(2023. 3. 24. 제조업 맞음 사고)'."""

    industry = "기타 업종" if industry == "기타" else industry
    parts = [f"{day.year}. {day.month}. {day.day}." if day else None, industry, f"{kind} 사고" if kind else None]
    label = " ".join(part for part in parts if part)
    return f"재해조사보고서({label})" if label else "재해조사보고서"


def investigation_cases_tool():
    def run(arguments, context):
        keywords = list(dict.fromkeys(word.strip() for word in arguments.keywords if word.strip()))
        rows = context.connection.execute(
            """
            SELECT ac.content_id, t.name, ac.accident_date, ac.industry_name, ac.accident_summary, ac.causes,
                   ac.prevention_measures, d.source_url,
                   (SELECT count(*) FROM unnest(%s::text[]) AS k(word)
                    WHERE strpos(concat_ws(' ', ac.accident_summary, ac.causes, ac.work_activity, ac.equipment),
                                 k.word) > 0) AS hits
            FROM public.accident_cases ac
            LEFT JOIN public.accident_types t ON t.id = ac.accident_type_id
            LEFT JOIN LATERAL (
                SELECT sd.source_url FROM public.content_document cd
                JOIN public.source_document sd ON sd.document_id = cd.document_id
                WHERE cd.content_id = ac.content_id ORDER BY sd.document_id LIMIT 1
            ) d ON true
            WHERE (%s::text IS NULL OR t.name = %s)
            ORDER BY hits DESC, ac.accident_date DESC NULLS LAST, ac.content_id
            LIMIT 3
            """,
            (keywords, arguments.accident_type, arguments.accident_type),
        ).fetchall()
        found = []

        for content_id, kind, day, industry, summary, causes, prevention, url, hits in rows:
            if not hits:
                continue

            text = f"사고 개요: {clip(summary, 500)}\n원인: {clip(causes, 600)}\n대책: {clip(str(prevention or ''), 500)}"
            found.append(Evidence(evidence_id=f"case:{content_id}", kind="investigation_case",
                                  title=_case_title(day, kind, industry), text=text,
                                  source_url=url, metadata={"accident_date": str(day) if day else None,
                                                            "accident_type": kind, "keyword_hits": hits}))

        return found

    return Tool("search_investigation_cases",
                "고용노동부 재해조사보고서(원인·대책이 정리된 사례)를 재해유형과 작업·설비 단어로 찾는다.",
                CaseSearchArguments, run)


def statistics_tool():
    def run(arguments, context):
        rows = context.connection.execute(
            """
            SELECT statistics_kind, period_start, period_end, accident_count, fatality_count, source_url
            FROM public.moel_fatal_accident_statistics
            WHERE dimension = 'accident_type' AND scope = %s AND category_name = %s
              AND (statistics_kind = 'final'
                   OR period_end = (SELECT max(period_end) FROM public.moel_fatal_accident_statistics
                                    WHERE statistics_kind = 'provisional' AND dimension = 'accident_type'))
            ORDER BY period_end DESC, period_start DESC
            """,
            (arguments.scope, arguments.category),
        ).fetchall()

        if not rows:
            return []

        scope = {"all": "전체 업종", "construction": "건설업", "manufacturing": "제조업", "other": "기타 업종"}[arguments.scope]
        lines = [f"{start}~{end} {'확정' if kind == 'final' else '잠정'}: 사고 {accidents}건, 사망 {deaths}명"
                 for kind, start, end, accidents, deaths, _ in rows[:6]]
        return [Evidence(evidence_id=f"stat:{arguments.category}:{arguments.scope}", kind="statistics",
                         title=f"고용노동부 사고사망 통계 · {arguments.category} · {scope}", text="\n".join(lines),
                         source_url=rows[0][5], metadata={"category": arguments.category, "scope": scope})]

    return Tool("accident_statistics", "고용노동부 사고사망 통계에서 재해유형별 사고·사망 수(연도별 확정, 올해 잠정)를 본다.",
                StatisticsArguments, run)


def linked_news_tool():
    def run(arguments, context):
        rows = context.connection.execute(
            """
            SELECT d.document_id, d.title, d.source_url, d.summary, d.body_text, r.relation_type
            FROM public.content_relation r
            JOIN public.content_document cd ON cd.content_id = r.related_content_id AND cd.item_key = 'article'
            JOIN public.source_document d ON d.document_id = cd.document_id
            WHERE r.source_content_id = %s AND r.relation_type IN ('REPRESENTATIVE_NEWS', 'RELATED_NEWS')
            ORDER BY (r.relation_type = 'REPRESENTATIVE_NEWS') DESC, d.document_id
            """,
            (context.extra["subject"]["content_id"],),
        ).fetchall()
        articles = []

        for document_id, title, url, summary, body, relation in rows:
            if is_roundup(title) or not (body or summary):
                continue

            articles.append(Evidence(evidence_id=f"news:{document_id}", kind="news", title=f"검증 기사 · {title}",
                                     text=clip(body or summary, 1500), source_url=url, metadata={"relation": relation}))

            if len(articles) == 2:
                break

        return articles

    return Tool("get_linked_news", "이 사고와 같은 사고로 검증되어 연결된 언론 기사 본문을 읽는다(인자 없음). "
                                   "공식 설명에 없는 작업 경위·원인 정황을 확인할 때 쓴다.", NoArguments, run)


def _rule_check(field, item, trace):
    kinds = {trace.evidence[key].kind for key in item.evidence_ids}

    if field == "applicable_rules" and not kinds & {"law_article", "document_chunk:statute"}:
        return "적용 법령 항목은 법령 조문 근거를 인용해야 합니다."

    if field == "similar_cases" and not kinds - SUBJECT_KINDS:
        return "유사 사례 비교는 그 사례의 근거를 인용해야 합니다."

    if field == "statistics" and "statistics" not in kinds:
        return "통계 항목은 통계 근거를 인용해야 합니다."

    if field == "trends" and "trend" not in kinds:
        return "추세 항목은 추세 계산 근거를 인용해야 합니다."

    if field == "history" and not kinds & HISTORY_KINDS:
        return "과거 기록 항목은 과거 사고나 과거 리포트 근거를 인용해야 합니다."

    return None


def incident_toolbox(*, law_search=None, embed=embed_texts, siren=True):
    """siren=False(독립 사고 기사)면 사이렌에만 있는 유사 사고·연결 기사 도구를 뺍니다."""

    return ToolBox([
        law_search_tool(search=law_search, embed=embed),
        document_search_tool(("investigation", "instruction", "press", "statute", "siren"), embed=embed),
        investigation_cases_tool(), *([similar_accidents_tool()] if siren else []), statistics_tool(),
        *([linked_news_tool()] if siren else []), accident_trend_tool(), past_reports_tool(),
    ])


INCIDENT_LIMITS = Limits(max_steps=4, max_calls_per_step=4, max_calls=12)


def investigate_incident(connection, siren_id, **options):
    """사이렌 사고 한 건을 조사해 브리핑과 조사 기록을 돌려줍니다.

    입력: connection(DB, 읽기만 함), siren_id, options(client·model·limits·law_search·embed·as_of, _investigate 참고)
    출력: {"agent", "model", "subject", "briefing", "dropped", "stop_reason", "assessments", "trace"}
    """

    subject, seed = load_siren(connection, siren_id)
    return _investigate(connection, subject, seed, siren=True, **options)


def investigate_news_incident(connection, document_id, **options):
    """사이렌에 없는 독립 사고 기사 한 건을 사이렌 사고와 같은 브리핑 형식으로 조사합니다. 출력은 investigate_incident와 같습니다."""

    subject, seed = load_news(connection, document_id)
    return _investigate(connection, subject, seed, siren=False, **options)


def _investigate(connection, subject, seed, *, siren, client=None, model=DEFAULT_MODEL, limits=INCIDENT_LIMITS,
                 law_search=None, embed=embed_texts, as_of=None):
    """입력: client·model(OpenAI), limits(조사 한도), law_search·embed(테스트 대체용), as_of(조사 기준일)"""

    context = ToolContext(connection=connection, as_of=as_of, extra={"subject": subject})

    # 받은 클라이언트는 호출한 쪽이 닫고, 여기서 만든 클라이언트는 실행이 끝나면 닫습니다.
    with nullcontext(client) if client else make_client(model) as active:
        # 사고 내용에 직접 적용되는 사업주 의무 조문(NFR-01 05 적용 조문 평가와 같은 방식)을 처음부터 근거로 줍니다.
        # 실패하면 계획 모델이 법령 검색 도구로 찾게 둡니다. law_search(테스트 대체)가 있으면 건너뜁니다.
        if law_search is None and subject.get("description"):
            try:
                rows = find_applicable_articles(connection, subject["description"], client=active, model=model,
                                                as_of=context.cutoff_date(), embed=embed)
            except (OpenAIError, ValueError):
                rows = []
            seed = [*seed, *(law_evidence(row) for row in rows)]

        def writer(state):
            return write_with_evidence(active, model, WRITE_GOAL, state, IncidentBriefing, extra_check=_rule_check)

        state = run_research(subject, planner=llm_planner(active, model, PLAN_GOAL), writer=writer,
                             toolbox=incident_toolbox(law_search=law_search, embed=embed, siren=siren), context=context,
                             limits=limits, seed=seed)
    briefing, dropped = state["result"]
    return {
        "agent": "incident_investigation", "model": model, "subject": subject,
        "briefing": briefing.model_dump(), "dropped": dropped, "stop_reason": state.get("stop_reason"),
        "assessments": state.get("assessments", []),
        "trace": {"calls": [call.model_dump() for call in state["trace"].calls],
                  "evidence": [item.model_dump() for item in state["trace"].evidence.values()]},
    }
