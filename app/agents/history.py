"""DB에 적재된 과거 리포트를 기억으로 쓰는 조회와 분야별 '최근 동향' 인사이트입니다(DB는 읽기만 함).

- 과거 리포트 조회: report.body_paragraphs에서 오늘 이전 항목을 찾습니다. 리포트 문장은 AI가 쓴 것이므로 근거에는
  그 항목의 원천(content_id, 원문 링크)을 함께 남깁니다.
- 최근 동향: 분야마다 오늘 소식, 최근 30일 그 분야 리포트 항목, 코드가 계산한 건수·추세만 근거로 주고 모델을 한 번
  불러 2~3줄을 씁니다. 숫자는 근거에 있는 값만 쓰도록 작성기(write_with_evidence)가 검사합니다.
"""
import hashlib
from collections import Counter
from datetime import date, timedelta

from pydantic import BaseModel, Field

from app.agents.evidence import Evidence, Trace
from app.agents.tools import Tool, clip
from app.agents.trend_tools import count_sirens
from app.agents.writing import write_with_evidence


FLOW_DAYS = 30
SECTION_NAMES = {"incident": "현장 사고", "law": "법령·제도 변경", "verdict": "판결·수사", "policy": "고용노동부 보도자료"}


def _as_date(value):
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def past_paragraphs(connection, as_of, *, domain=None, keyword=None, accident_type=None, days=90, limit=8):
    """오늘(as_of) 이전 리포트 항목을 최근 순으로 찾습니다. 같은 소식은 가장 최근 리포트의 항목 하나만 돌려줍니다.

    출력: [{"report_id", "report_date", "paragraph"}]
    """

    as_of = _as_date(as_of)
    rows = connection.execute(
        """
        SELECT r.report_id, r.report_date, p.value
        FROM public.report r CROSS JOIN LATERAL jsonb_array_elements(r.body_paragraphs) AS p(value)
        WHERE r.report_type = 'DAILY' AND r.report_date < %s AND r.report_date >= %s
          AND (%s::text IS NULL OR p.value->>'domain' = %s)
          AND (%s::text IS NULL OR p.value->>'accident_type' = %s)
          AND (%s::text IS NULL OR strpos(concat_ws(' ', p.value->>'title', p.value->>'facts'), %s) > 0)
          AND p.value ? 'evidence_id' AND p.value->>'group' IN ('primary', 'references')
        ORDER BY r.report_date DESC, r.report_id DESC
        """,
        (as_of, as_of - timedelta(days=days), domain, domain, accident_type, accident_type, keyword, keyword),
    ).fetchall()
    found, seen = [], set()

    for report_id, report_date, paragraph in rows:
        if paragraph["evidence_id"] in seen:
            continue

        seen.add(paragraph["evidence_id"])
        found.append({"report_id": report_id, "report_date": report_date, "paragraph": paragraph})

        if len(found) >= limit:
            break

    return found


def paragraph_evidence(item):
    """과거 리포트 항목을 근거로 바꿉니다. 원천 링크와 content_id를 남겨 원문까지 따라갈 수 있게 합니다."""

    paragraph = item["paragraph"]
    analysis = paragraph.get("analysis") or {}
    extra = analysis.get("causes", [])[:1] or [change.get("meaning", "") for change in analysis.get("changes", [])[:1]]
    text = clip(" ".join(part for part in (paragraph.get("facts"), *extra) if part), 600)
    return Evidence(
        evidence_id=f"pastreport:{item['report_id']}:{paragraph['evidence_id']}", kind="past_report",
        title=f"{item['report_date']} 리포트 · {paragraph['domain']} · {paragraph['title']}", text=text,
        source_url=paragraph.get("source_url"),
        metadata={"report_date": str(item["report_date"]), "domain": paragraph["domain"],
                  "content_id": paragraph.get("content_id"), "accident_type": paragraph.get("accident_type")},
    )


class PastReportArguments(BaseModel):
    keyword: str | None = Field(default=None, min_length=2, max_length=30,
                                description="과거 리포트 제목·핵심 내용에서 찾을 단어(예: 한솔제지, 지붕, 산업안전보건법 시행령)")
    accident_type: str | None = Field(default=None, max_length=10, description="사이렌 재해유형(예: 떨어짐)")
    days: int = Field(default=90, ge=7, le=365, description="오늘 이전 며칠까지 볼지")


def past_reports_tool():
    def run(arguments, context):
        if not (arguments.keyword or arguments.accident_type):
            raise ValueError("찾을 단어나 재해유형 중 하나를 지정하세요.")

        as_of = context.cutoff_date()

        if as_of is None:
            return []

        items = past_paragraphs(context.connection, as_of, keyword=arguments.keyword,
                                accident_type=arguments.accident_type, days=arguments.days, limit=5)
        return [paragraph_evidence(item) for item in items]

    return Tool("past_reports",
                "앞서 발행한 일일 리포트에서 같은 회사·작업·법령·재해유형을 다룬 항목을 찾는다. '과거에 이런 일이 있었다', "
                "'앞서 다룬 개정의 후속이다'를 판단할 때 쓴다. 결과가 없으면 과거 기록이 없는 것이다.",
                PastReportArguments, run)


FLOW_GOAL = """이 담당 분야 리포트 맨 아래에 둘 '최근 동향' 인사이트를 쓴다. 쓸 만한 인사이트가 없으면 빈 목록이 정답이다.
담당자 리포트는 법령·정책 변화 중심이므로 사고 사례의 반복이나 사고 추세는 다루지 않는다.
- insights: 0~2개. 아래 중 하나에 해당할 때만 쓴다.
  ① 오늘 법령·제도 소식이 앞서 리포트(past_report)에서 다룬 입법·행정예고나 개정의 후속이다(예: 예고 → 공포·시행).
  ② 같은 법령·제도·감독 분야의 개정이나 정책 소식이 최근 리포트에 이어서 나와 한 방향으로 바뀌고 있다.
  ③ 오늘 판결과 같은 쟁점(경영책임자 의무, 도급인 책임 등)의 판결이 최근 리포트에 있다.
  리포트 항목 수를 센 집계만 있으면 쓰지 않는다.
- 건수는 다시 나열하지 않는다. 무엇이 이어지거나 바뀌고 있는지와 그래서 담당자가 어느 사내 기준·문서·일정을
  먼저 확인해야 하는지를 한두 문장으로 쓴다.
- "~로 해석할 근거는 없다", "~는 확인되지 않는다", "~로 합산해 해석하지 않아야 한다" 같은 한계 문장과
  오늘 소식만 요약하는 문장은 쓰지 않는다."""


class FlowInsight(BaseModel):
    text: str
    evidence_ids: list[str]


class DomainFlow(BaseModel):
    insights: list[FlowInsight]
    gaps: list[str]


def _flow_check(field, item, trace):
    cited = [trace.evidence[key] for key in item.evidence_ids]
    kinds = {source.kind for source in cited}
    rising = any(source.kind == "trend" and "증가" in source.text for source in cited)

    # 과거 리포트와 이어지거나 실제로 증가한 추세일 때만 인사이트로 봅니다(리포트 항목 수 집계만으로는 쓰지 않음).
    if "past_report" not in kinds and not rising:
        return "최근 동향은 반복을 보여주는 과거 리포트나 '증가' 판정 추세를 인용해야 합니다. 없으면 이 인사이트를 빼세요."

    return None


def domain_flow(connection, client, model, payload, domain, as_of):
    """한 분야의 최근 동향 인사이트를 씁니다. 과거 리포트도 추세도 없으면 모델을 부르지 않고 None을 돌려줍니다.

    출력: {"insights": [{"text", "evidence_ids"}], "sources": {근거 ID: {title, kind, source_url}}, "dropped"} 또는 None
    """

    as_of = _as_date(as_of)
    report = payload["reports"][domain]
    today = [(item["evidence_id"], payload["evidence"][item["evidence_id"]])
             for group in ("primary", "references") for item in report.get(group, [])]

    if not today:
        return None

    seed = [Evidence(evidence_id=f"today:{key}", kind="today",
                     title=f"오늘 소식 · {record.get('title') or ''}",
                     text=clip(record.get("description") or record.get("body_excerpt") or record.get("title") or "", 300),
                     source_url=record.get("source_url"),
                     metadata={"accident_type": record.get("accident_type")}) for key, record in today]
    # 개편 전 리포트에 남아 있는 사고 항목은 법령·정책 흐름의 근거로 쓰지 않습니다.
    past = [item for item in past_paragraphs(connection, as_of, domain=domain, days=FLOW_DAYS, limit=40)
            if item["paragraph"].get("section") != "incident"][:15]
    seed.extend(paragraph_evidence(item) for item in past)

    if past:
        sections = Counter(SECTION_NAMES.get(item["paragraph"]["section"], "기타") for item in past)
        types = Counter(item["paragraph"]["accident_type"] for item in past if item["paragraph"].get("accident_type"))
        lines = [f"최근 {FLOW_DAYS}일 {domain} 리포트 항목 {len(past)}건: "
                 + ", ".join(f"{name} {count}건" for name, count in sections.most_common())]

        if types:
            lines.append("사고 유형: " + ", ".join(f"{name} {count}건" for name, count in types.most_common()))

        seed.append(Evidence(evidence_id=f"flow:{domain}", kind="flow_counts",
                             title=f"최근 {FLOW_DAYS}일 {domain} 리포트 집계(코드 계산)", text="\n".join(lines)))

    for accident_type in sorted({record.get("accident_type") for _, record in today if record.get("accident_type")}):
        counts = count_sirens(connection, as_of, accident_type=accident_type)
        lines = [f"최근 {days}일 {value['current']}건, 직전 {days}일 {value['previous']}건, 전년 같은 기간 "
                 f"{value['last_year']}건 → {value['label']}" for days, value in counts.items()]
        key = hashlib.sha256(accident_type.encode()).hexdigest()[:10]
        seed.append(Evidence(evidence_id=f"trend:{key}", kind="trend", title=f"사이렌 중대재해 게시 추세 · {accident_type}",
                             text="\n".join(lines)))

    if not any(item.kind in ("past_report", "trend") for item in seed):
        return None

    trace = Trace(evidence={item.evidence_id: item for item in seed})
    state = {"subject": {"domain": domain, "report_date": str(as_of)}, "trace": trace, "assessments": []}
    flow, dropped = write_with_evidence(client, model, FLOW_GOAL, state, DomainFlow, extra_check=_flow_check)
    sources = {key: {"title": trace.evidence[key].title, "kind": trace.evidence[key].kind,
                     "source_url": trace.evidence[key].source_url}
               for insight in flow.insights for key in insight.evidence_ids}
    return {"insights": [insight.model_dump() for insight in flow.insights], "sources": sources, "dropped": dropped}
