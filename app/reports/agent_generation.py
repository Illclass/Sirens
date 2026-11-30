"""에이전트 브리핑 사고 보고서를 씁니다(모델).

사고 한 건마다 근거를 모읍니다.
- 사고 에이전트(app.agents.incident)의 조사: 사고 설명·검증 기사·법령 조문·유사 사고·판결·추세
- 데이터 패턴(agent_patterns): 최근 1년 공개 사이렌 사고의 반복·업종·시간대, 재해조사보고서의 반복 원인·대책과 대표 사례 원문
이 근거로 핵심 발견(숫자와 의미)·사고가 나는 과정·대표 사례·예방·적용 법령과 책임·담당자가 챙길 일을 보고서체로 씁니다.
공식 사고사망 통계(agent_statistics.type_section)는 모델 문장이 아니라 코드가 만든 문장과 그래프 데이터로 따로 붙입니다.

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
from app.reports.agent_statistics import type_section

REPORT_GOAL = """안전 담당자가 읽는 사고 분석 보고서를 보고서체 평서문("~다")으로 쓴다. 비유·감탄·수사적 표현을 쓰지 않는다.
한 문장은 한 가지 사실이나 판단만 담고, 숫자는 근거에 적힌 그대로 쓴다.
분석의 중심은 데이터와 재해조사 사실이다. pattern:sirens(최근 1년 공개 사이렌 사고), pattern:cases(재해조사보고서 반복 원인·대책),
case:<번호>(대표 재해조사보고서 원문: 재해발생 과정·원인·대책)를 적극 인용한다.
모든 문장은 담당자가 새로 알게 되는 사실이거나 바로 할 수 있는 일이어야 한다. "~와 별개로 주의해야 한다",
"~를 근거로 삼지 않아야 한다", "~를 낮게 보면 안 된다"처럼 어느 사고에나 붙일 수 있는 당부 문장은 쓰지 않는다.
- title: 지역·작업·사고 형태를 담은 제목(25자 이내, 숫자 없이). 예: "거제 조선소 비계 자재 유도 중 추락".
- headline: 한 줄 1개(60자 이내). investigation_notes의 headline_mode를 따른다.
  · finding: 가장 중요한 핵심 발견을 사실과 숫자로 쓴다. 예: "최근 1년 비계 추락 17건은 모두 건설업, 이번 사고는 제조업이다".
  · risk: 데이터 패턴이 약한 사고다. 이 사고의 위험 지점과 핵심 조치를 짧은 구절로 쓴다(40자 이내).
    "~해야 한다" 같은 문장으로 끝내지 않고 "위험 지점 — 핵심 조치" 형태의 명사구로 쓴다.
    예: "롤러 후진 구역 진입 — 작업 구역 분리와 유도자 신호가 관건".
  어느 경우든 사고 시각·날짜·피해("사망했다")를 되풀이하지 않는다(그 내용은 summary에 쓴다).
- summary: 사고 개요 1개. 언제·어디서·어떤 작업 중·어떤 피해였는지 1~2문장. 검증 기사에 작업 경위가 있으면 "보도에 따르면"으로 덧붙인다.
- findings: 핵심 발견 1~3개. 각각 숫자 하나 이상과 그 의미를 2문장으로 쓴다. 후보는 다음 세 가지다:
  ① 같은 유형·같은 작업 사고가 얼마나 반복됐나(공개 사이렌 사고 기준임을 밝힌다)
  ② 이번 사고가 업종·시간대·달 패턴과 같은지 다른지
  ③ 재해조사보고서에서 가장 많이 반복된 원인 요인과 그 비중(○건 중 ○건)
  고르는 기준(근거의 '판정:' 줄은 코드가 정한 것이므로 그대로 따르되, '판정', '드묾', '흔함' 같은 판정 문구는 본문에 옮기지 않는다):
  - 이 사고를 이해하는 데 가장 새로운 정보를 주는 것부터 고른다. 모든 사고에 똑같이 할 말은 쓰지 않는다.
  - 판정에서 이번 업종이나 시간대가 '드묾'이면 ②를 우선한다. 둘 다 '흔함'이면 ②는 쓰지 않는다.
  - ①은 판정이 '반복됨'일 때만 '반복'이라고 쓴다. '반복으로 보지 않음'이면 반복이라는 말을 쓰지 않는다.
  - ③은 판정이 '반복 원인으로 볼 수 있음'일 때만 쓴다. 아니면 대표 사례(cases)로만 다룬다.
  - 쓸 만한 발견이 적으면 적게 쓴다. 같은 근거에서 발견 두 개를 만들지 않는다. 공식 사고사망 통계는 코드가 따로 싣으므로 쓰지 않는다.
- causes: 같은 유형 사고가 어떻게 일어나는지 1개(3~4문장). 대표 재해조사 사례의 재해발생 과정과 원인에서 확인된 사실로 쓴다:
  어떤 작업 단계에서, 무엇이 없거나 잘못돼 사고로 이어졌는지를 사례 이름과 함께 단정형으로 쓴다
  (예: "부산 사례는 창호를 옮겨 다는 중 비계 단부에서, 추락방호망이 없어 떨어졌다").
  여러 사례에 공통된 단계나 빠진 조치가 있으면 그것을 짚는다. 이번 사고에 대입하는 문장은 마지막 한 문장만 쓰고,
  '가능성'·'추정' 표현은 그 한 문장에서만 쓴다.
- cases: 대표 재해조사 사례 1~2개. 사례마다 무슨 작업 중 어떻게 사고가 났는지, 조사에서 확인된 원인, 보고서가 제시한 대책을 2~3문장으로 쓴다.
  causes에서 이미 쓴 사례 문장을 그대로 되풀이하지 않는다.
- prevention: 예방 조치 2~3개. 재해조사보고서 예방대책에서 반복된 조치를 우선하고, 이번 작업에 맞게 한 문장씩 쓴다.
- legal: 적용 법령과 책임 1~2개. 이 작업에 적용되는 법령 조문의 의무(누가, 어떤 작업에서, 무엇을)를 조문 번호와 함께 쓰고,
  비슷한 사고의 판결 근거가 있으면 처벌 수준(형량·벌금)을 근거에 적힌 그대로 덧붙인다.
- checklist: 안전 담당자가 이번 주에 챙길 일 3개. "~을 점검한다"처럼 행동으로 끝나는 한 문장씩. 사내 현황은 추정하지 않는다.
- "안전수칙 미준수", "안전관리 소홀"처럼 모든 사고에 해당하는 일반론은 쓰지 않는다. 근거가 없는 항목은 빈 배열로 두고 gaps에 쓴다."""


class Finding(BaseModel):
    text: str
    evidence_ids: list[str]


class AgentCaseReport(BaseModel):
    title: str
    headline: list[Finding]
    summary: list[Finding]
    findings: list[Finding]
    causes: list[Finding]
    cases: list[Finding]
    prevention: list[Finding]
    legal: list[Finding]
    checklist: list[Finding]
    gaps: list[str]


SECTIONS = ("headline", "summary", "findings", "causes", "cases", "prevention", "legal", "checklist")
JUDGMENT_WORDS = ("판정", "드묾", "흔함")
# 헤드라인이 사고 개요(시각·날짜·피해)를 되풀이하는지 봅니다.
SUMMARY_LIKE = re.compile(r"\d{1,2}\s*시(?:\s*\d{1,2}\s*분)?\s*경?|\d{1,2}:\d{2}|\d{1,2}\s*월\s*\d{1,2}\s*일|사망했|숨졌|숨진|목숨")
# 어느 사고에나 붙는 당부 문장입니다. 새로운 정보가 없어 다시 쓰게 합니다.
EMPTY_ADVICE = re.compile(r"별개로|근거로\s*삼지|낮게\s*보|간과해서는|경각심")
SPECULATION = re.compile(r"가능성|추정")


def _judgment_check(field, item, trace):
    """판정 문구, 개요를 되풀이하는 헤드라인, 빈 당부 문장, 추정으로만 채운 원인 분석을 다시 쓰게 합니다."""

    text = item.text
    found = next((word for word in JUDGMENT_WORDS if word in text), None)

    if found:
        return f"본문에 내부 판정 문구('{found}')가 있습니다. 판정에 맞는 사실과 의미로 다시 쓰세요."

    summary_like = SUMMARY_LIKE.search(text) if field == "headline" else None

    if summary_like:
        return (f"헤드라인이 사고 개요('{summary_like.group(0)}')를 되풀이합니다. 개요는 summary에 두고, "
                "헤드라인은 핵심 발견이나 위험 지점과 핵심 조치로 쓰세요.")

    advice = EMPTY_ADVICE.search(text)

    if advice:
        return f"어느 사고에나 붙는 당부 문장('{advice.group(0)}')입니다. 새로 알게 되는 사실이나 할 일로 쓰세요."

    if field == "causes" and len(SPECULATION.findall(text)) > 1:
        return ("원인 분석이 추정 표현으로 채워졌습니다. 재해조사 사례에서 확인된 사실을 단정형으로 쓰고, "
                "추정은 이번 사고에 대입하는 마지막 한 문장에서만 쓰세요.")

    return None


def _title_check(report):
    """제목은 근거 검사를 받지 않는 칸이라 숫자를 막고 길이를 제한합니다. 어기면 빈 값으로 둡니다."""

    title = report.title if report.title and not any(ch.isdigit() for ch in report.title) and len(report.title) <= 30 else ""
    return report.model_copy(update={"title": title})


def write_case_report(investigation, statistics=None, official_type=None, patterns=None, *, industry=None, as_of=None,
                      client=None, model=DEFAULT_MODEL):
    """사고 에이전트 조사 결과와 데이터 패턴으로 보고서를 씁니다.

    입력: investigation(investigate_incident 결과), statistics(agent_statistics.build_statistics 결과),
          official_type(공식 통계 유형), patterns(agent_patterns.build_patterns 결과), industry(사고 업종 글자),
          as_of(발행일), client·model(OpenAI)
    출력: {"report": AgentCaseReport dict, "dropped": [...], "headline_mode", "statistics": 통계 칸(코드 문장·그래프, 없으면 None),
          "evidence": {근거 ID: 근거 dict}}
          evidence는 보고서가 인용한 근거만 담아 화면의 근거 링크에 씁니다.
    """

    trace = Trace(evidence={item["evidence_id"]: Evidence.model_validate(item)
                            for item in investigation["trace"]["evidence"]})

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
            "statistics": type_section(statistics, official_type, industry, as_of),
            "evidence": {key: trace.evidence[key].model_dump() for key in sorted(cited) if key in trace.evidence}}


def build_case_report(connection, case, statistics=None, *, client=None, model=DEFAULT_MODEL, as_of=None):
    """사고 한 건을 조사하고 보고서까지 씁니다. 출력은 write_case_report 결과에 사고 정보와 조사 메타를 더한 dict입니다."""

    as_of = as_of or date.today()

    with nullcontext(client) if client else make_client(model) as active:
        investigation = investigate_incident(connection, case["siren_id"], client=active, model=model, as_of=as_of)
        patterns = build_patterns(connection, case, as_of)
        written = write_case_report(investigation, statistics, case.get("official_type"), patterns,
                                    industry=case.get("industry"), as_of=as_of, client=active, model=model)

    return {**written, "patterns": patterns, "siren_id": case["siren_id"], "accident_type": case.get("accident_type"),
            "official_type": case.get("official_type"),
            "investigation": {"model": investigation["model"], "stop_reason": investigation["stop_reason"],
                              "dropped": investigation["dropped"]}}
