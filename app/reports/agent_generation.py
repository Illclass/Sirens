"""에이전트 브리핑 사고 보고서를 씁니다(모델).

사고 한 건마다 근거를 모읍니다.
- 사고 에이전트(app.agents.incident)의 조사: 사고 설명·검증 기사·법령 조문·유사 사고·판결·추세
- 데이터 패턴(agent_patterns): 최근 1년 공개 사이렌 사고의 반복·업종·시간대, 재해조사보고서의 반복 원인·대책과 대표 사례 원문
- 공식 통계(agent_statistics): 같은 유형의 올해 증감·계절성·전망
이 근거로 핵심 발견(숫자와 의미)·원인 분석·대표 사례·예방·회사 영향·담당자가 챙길 일을 보고서체로 씁니다.

문장마다 인용한 근거가 있는지, 숫자가 인용한 근거에 그대로 있는지 write_with_evidence가 검사하고,
통과하지 못한 문장은 보고서에서 빼고 dropped에 남깁니다.
"""
import re
from contextlib import nullcontext
from datetime import date

from pydantic import BaseModel

from app.agents.evidence import Evidence, Trace
from app.agents.incident import investigate_incident
from app.agents.llm import DEFAULT_MODEL, make_client
from app.agents.writing import write_with_evidence
from app.reports.agent_patterns import build_patterns, pattern_evidence, weak_pattern

STATISTICS_EVIDENCE = "stat:agent"
QUARTER_NAMES = {1: "1분기(1~3월)", 2: "2분기(4~6월)", 3: "3분기(7~9월)", 4: "4분기(10~12월)"}
REPORT_GOAL = """안전 담당자가 읽는 사고 분석 보고서를 보고서체 평서문("~다")으로 쓴다. 비유·감탄·수사적 표현을 쓰지 않는다.
한 문장은 한 가지 사실이나 판단만 담고, 숫자는 근거에 적힌 그대로 쓴다.
분석의 중심은 데이터 패턴이다. pattern:sirens(최근 1년 공개 사이렌 사고), pattern:cases(재해조사보고서 반복 원인·대책),
case:<번호>(대표 재해조사보고서 원문)를 적극 인용해, 이 사고가 반복되는 패턴 안에 있는지 밖에 있는지와 그 의미를 짚는다.
- title: 지역·작업·사고 형태를 담은 제목(25자 이내, 숫자 없이). 예: "거제 조선소 비계 자재 유도 중 추락".
- headline: 한 줄 1개(60자 이내). investigation_notes의 headline_mode를 따른다.
  · finding: 가장 중요한 핵심 발견을 사실과 숫자로 쓴다. 예: "최근 1년 비계 추락 17건은 모두 건설업, 이번 사고는 제조업이다".
  · risk: 데이터 패턴이 약한 사고다. 이 사고의 위험 지점과 핵심 조치를 짧은 구절로 쓴다(40자 이내).
    "~해야 한다" 같은 문장으로 끝내지 않고 "위험 지점 — 핵심 조치" 형태의 명사구로 쓴다.
    예: "롤러 후진 구역 진입 — 작업 구역 분리와 유도자 신호가 관건".
  어느 경우든 사고 시각·날짜·피해("사망했다")를 되풀이하지 않는다(그 내용은 summary에 쓴다).
- summary: 사고 개요 1개. 언제·어디서·어떤 작업 중·어떤 피해였는지 1~2문장. 검증 기사에 작업 경위가 있으면 "보도에 따르면"으로 덧붙인다.
- findings: 핵심 발견 2~3개. 각각 숫자 하나 이상과 그 의미를 2문장으로 쓰고, reason에 이 발견을 고른 이유를
  숫자 없이 한 구절로 쓴다(화면에는 나오지 않고 판단 기록으로 남는다). 후보는 다음 네 가지다:
  ① 같은 유형·같은 작업 사고가 얼마나 반복됐나(공개 사이렌 사고 기준임을 밝힌다)
  ② 이번 사고가 업종·시간대·달 패턴과 같은지 다른지
  ③ 재해조사보고서에서 가장 많이 반복된 원인 요인과 그 비중(○건 중 ○건)
  ④ 공식 통계(stat:agent)의 올해 증감·많이 나는 분기·전망
  고르는 기준(근거의 '판정:' 줄은 코드가 정한 것이므로 그대로 따르되, '판정', '변화 큼', '드묾' 같은 판정 문구는 본문에 옮기지 않는다):
  - 이 사고를 이해하는 데 가장 새로운 정보를 주는 것부터 고른다. 모든 사고에 똑같이 할 말은 뒤로 미룬다.
  - 판정에서 이번 업종이나 시간대가 '드묾'이면 ②를 우선한다. 둘 다 '흔함'이면 ②는 쓰지 않는다.
  - ①은 판정이 '반복됨'일 때만 '반복'이라고 쓴다. '반복으로 보지 않음'이면 반복이라는 말을 쓰지 않는다.
  - ③은 판정이 '반복 원인으로 볼 수 있음'일 때만 쓴다. 아니면 대표 사례(cases)로만 다룬다.
  - ④는 통계 근거의 판정이 '변화 큼'이거나 '많이 나는 분기에 발생'일 때만 쓴다.
  - 쓸 만한 발견이 2개뿐이면 2개만 쓴다. 같은 근거에서 발견 두 개를 만들지 않는다.
- causes: 원인 분석 1개(3~4문장). 재해조사보고서에서 반복된 원인 요인을 이번 사고의 작업에 대입해 직접 원인 → 관리 공백 순으로 쓰고,
  추정임을 밝힌다("~했을 가능성이 크다"). 대표 사례의 재해발생 과정에서 확인되는 공통 단계(예: 작업 위치를 옮기는 중)를 근거로 든다.
- cases: 대표 재해조사 사례 1~2개. 사례마다 무슨 작업 중 어떻게 사고가 났는지, 조사에서 확인된 원인, 보고서가 제시한 대책을 2~3문장으로 쓴다.
- prevention: 예방 조치 2~3개. 재해조사보고서 예방대책에서 반복된 조치를 우선하고, 이번 작업에 맞게 한 문장씩 쓴다.
- impact: 회사에 주는 영향 1~2개. 이 작업에 적용되는 법령 의무를 우선하고, 비슷한 사고의 판결 근거가 있으면 처벌 수준을 쓴다.
  findings에 쓴 통계를 되풀이하지 않는다.
- checklist: 안전 담당자가 이번 주에 챙길 일 3개. "~을 점검한다"처럼 행동으로 끝나는 한 문장씩. 사내 현황은 추정하지 않는다.
- "안전수칙 미준수", "안전관리 소홀"처럼 모든 사고에 해당하는 일반론은 쓰지 않는다. 근거가 없는 항목은 빈 배열로 두고 gaps에 쓴다."""


class Finding(BaseModel):
    text: str
    evidence_ids: list[str]


class KeyFinding(BaseModel):
    text: str
    reason: str
    evidence_ids: list[str]


class AgentCaseReport(BaseModel):
    title: str
    headline: list[Finding]
    summary: list[Finding]
    findings: list[KeyFinding]
    causes: list[Finding]
    cases: list[Finding]
    prevention: list[Finding]
    impact: list[Finding]
    checklist: list[Finding]
    gaps: list[str]


SECTIONS = ("headline", "summary", "findings", "causes", "cases", "prevention", "impact", "checklist")


BIG_CHANGE_RATE = 10


def _statistics_judgment(item, accident_month):
    """공식 통계를 보고서에 쓸지 판단할 근거입니다. 증감률 ±10% 이상이면 변화 큼, 사고 달이 가장 많은 분기면 그 사실을 적습니다."""

    change = item["year_to_date"]
    rate = change and change["rate"]
    parts = ["변화 큼" if rate is not None and abs(rate) >= BIG_CHANGE_RATE else "변화 작음"]
    peak = item["seasonality"] and item["seasonality"]["peak_quarter"]

    if peak and accident_month:
        parts.append("많이 나는 분기에 발생" if (accident_month - 1) // 3 + 1 == peak else "많이 나는 분기 아님")

    return ", ".join(parts)


def statistics_evidence(statistics, official_type, accident_month=None):
    """공식 통계에서 이 사고 유형의 숫자를 근거 하나로 만듭니다. 연결된 공식 유형이 없거나 통계가 없으면 None입니다."""

    if not statistics or not official_type:
        return None

    item = next((entry for entry in statistics["accident_types"]["all"] if entry["name"] == official_type), None)

    if item is None:
        return None

    basis = statistics["basis"]
    period = f"{basis['year']}년 1~{basis['quarter'] * 3}월"
    lines = []

    if item["year_to_date"]:
        change = item["year_to_date"]
        rate = f"({change['rate']:+}%)" if change["rate"] is not None else ""
        lines.append(f"{period} 사망 {change['current']}명, 전년 같은 기간 {change['previous']}명, "
                     f"증감 {change['change']:+}명{rate}")

    if item["annual"]:
        lines.append("연간 사망: " + ", ".join(
            f"{value['year']}년 {value['fatalities']}명({'확정' if value['kind'] == 'final' else '잠정'})"
            for value in item["annual"]))

    if item["seasonality"]:
        peak = item["seasonality"]["peak_quarter"]
        lines.append(f"많이 발생하는 분기: {QUARTER_NAMES[peak]}, 연간의 {item['seasonality']['shares'][peak - 1]}%")

    this_year = item["forecast"]["this_year"]

    if this_year:
        lines.append(f"{basis['year']}년 연간 사망 전망 {this_year['low']}~{this_year['high']}명"
                     f"(지난 {this_year['basis_years']}개 해 분기 비율 기준)")

    if not lines:
        return None

    lines.append("판정: " + _statistics_judgment(item, accident_month))
    return Evidence(evidence_id=STATISTICS_EVIDENCE, kind="statistics",
                    title=f"고용노동부 사고사망 통계 · {official_type} · 전체 업종 ({basis['year']}년 {basis['quarter']}분기 잠정 기준)",
                    text="\n".join(lines), source_url=(basis["source_urls"] or [None])[0],
                    metadata={"category": official_type})


JUDGMENT_WORDS = ("판정", "변화 큼", "변화 작음", "드묾", "흔함")
# 헤드라인이 사고 개요(시각·날짜·피해)를 되풀이하는지 봅니다.
SUMMARY_LIKE = re.compile(r"\d{1,2}\s*시(?:\s*\d{1,2}\s*분)?\s*경?|\d{1,2}:\d{2}|\d{1,2}\s*월\s*\d{1,2}\s*일|사망했|숨졌|숨진|목숨")


def _judgment_check(field, item, trace):
    """본문에 내부 판정 문구가 나오거나, 헤드라인이 사고 개요를 되풀이하면 다시 쓰게 합니다."""

    text = item.text
    found = next((word for word in JUDGMENT_WORDS if word in text), None)

    if found:
        return f"본문에 내부 판정 문구('{found}')가 있습니다. 판정에 맞는 사실과 의미로 다시 쓰세요."

    summary_like = SUMMARY_LIKE.search(text) if field == "headline" else None

    if summary_like:
        return (f"헤드라인이 사고 개요('{summary_like.group(0)}')를 되풀이합니다. 개요는 summary에 두고, "
                "헤드라인은 핵심 발견이나 위험 지점과 핵심 조치로 쓰세요.")

    return None


def type_statistics(statistics, official_type):
    """이 사고 유형의 공식 통계를 화면 그래프용 데이터로 돌려줍니다(문장과 상관없이 항상 붙임). 없으면 None입니다."""

    if not statistics or not official_type:
        return None

    item = next((entry for entry in statistics["accident_types"]["all"] if entry["name"] == official_type), None)

    if item is None:
        return None

    basis = statistics["basis"]
    return {"name": official_type, "scope": "전체 업종", "source": basis["source"],
            "basis": {"year": basis["year"], "quarter": basis["quarter"], "kind": basis["kind"]},
            **{key: item[key] for key in ("quarterly", "annual", "year_to_date", "seasonality", "forecast")}}


def _title_check(report):
    """제목은 근거 검사를 받지 않는 칸이라 숫자를 막고 길이를 제한합니다. 어기면 빈 값으로 둡니다."""

    title = report.title if report.title and not any(ch.isdigit() for ch in report.title) and len(report.title) <= 30 else ""
    return report.model_copy(update={"title": title})


def write_case_report(investigation, statistics=None, official_type=None, patterns=None, *, client=None,
                      model=DEFAULT_MODEL):
    """사고 에이전트 조사 결과로 보고서를 씁니다.

    입력: investigation(investigate_incident 결과), statistics(agent_statistics.build_statistics 결과),
          official_type(공식 통계 유형), patterns(agent_patterns.build_patterns 결과), client·model(OpenAI)
    출력: {"report": AgentCaseReport dict, "dropped": [...], "statistics": 이 유형 공식 통계(그래프용, 없으면 None),
          "evidence": {근거 ID: 근거 dict}}
          evidence는 보고서가 인용한 근거만 담아 화면의 근거 링크에 씁니다. findings의 reason은 고른 이유 기록입니다.
    """

    trace = Trace(evidence={item["evidence_id"]: Evidence.model_validate(item)
                            for item in investigation["trace"]["evidence"]})
    accident_day = investigation["subject"].get("accident_date")
    accident_month = int(str(accident_day)[5:7]) if accident_day else None
    stat = statistics_evidence(statistics, official_type, accident_month)

    if stat:
        trace.evidence[stat.evidence_id] = stat

    # 재해조사 대표 사례는 사고 에이전트가 찾은 같은 사례보다 원문(재해발생 과정·원인·대책)이 많아 덮어씁니다.
    for item in pattern_evidence(patterns) if patterns else []:
        trace.evidence[item.evidence_id] = item

    headline_mode = "risk" if weak_pattern(patterns) else "finding"
    state = {"subject": investigation["subject"], "trace": trace,
             "assessments": [{"headline_mode": headline_mode}, {"incident_briefing": investigation["briefing"]}]}

    with nullcontext(client) if client else make_client(model) as active:
        report, dropped = write_with_evidence(active, model, REPORT_GOAL, state, AgentCaseReport,
                                              extra_check=_judgment_check)

    report = _title_check(report)
    cited = {key for name in SECTIONS for item in getattr(report, name) for key in item.evidence_ids}
    return {"report": report.model_dump(), "dropped": dropped, "headline_mode": headline_mode,
            "statistics": type_statistics(statistics, official_type),
            "evidence": {key: trace.evidence[key].model_dump() for key in sorted(cited) if key in trace.evidence}}


def build_case_report(connection, case, statistics=None, *, client=None, model=DEFAULT_MODEL, as_of=None):
    """사고 한 건을 조사하고 보고서까지 씁니다. 출력은 write_case_report 결과에 사고 정보와 조사 메타를 더한 dict입니다."""

    with nullcontext(client) if client else make_client(model) as active:
        investigation = investigate_incident(connection, case["siren_id"], client=active, model=model, as_of=as_of)
        patterns = build_patterns(connection, case, as_of or date.today())
        written = write_case_report(investigation, statistics, case.get("official_type"), patterns,
                                    client=active, model=model)

    return {**written, "patterns": patterns, "siren_id": case["siren_id"], "accident_type": case.get("accident_type"),
            "official_type": case.get("official_type"),
            "investigation": {"model": investigation["model"], "stop_reason": investigation["stop_reason"],
                              "dropped": investigation["dropped"]}}
