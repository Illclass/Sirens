"""에이전트 모드의 '통계 분석' 화면을 만듭니다.

1. 카드(코드): 올해 한눈에 · 업종별 주력 위험 · 늘어난 곳/줄어든 곳 · 다가오는 분기에 많아지는 유형 · 한 번 나면 큰 유형.
   숫자와 문장 모두 공식 사고사망 통계(agent_statistics)로 코드가 만듭니다.
2. 이유(코드 + 모델): 변화가 큰 항목을 코드가 골라 다음 근거를 모읍니다.
   - 건수·규모 분해: 사고 건수가 변했는지, 사고 1건당 사망이 변했는지(대형 사고 영향)
   - 업종별 증가분: 유형 변화가 어느 업종에서 나왔는지
   - 공개 사이렌 사례: 그 유형·업종의 올해 사고가 어떤 작업에서 났는지(작업 단어별 건수와 경위)
   - 수집 기사·판결 기사·보도자료: 같은 기간 같은 유형·지역의 사고 보도(사망자 수가 많은 순)
   모델은 이 근거만으로 맨 위 요약 3줄과 항목별 이유를 쓰고, 문장마다 근거·숫자 검사를 받습니다.
   통계에 없는 원인은 추정하지 않습니다. 기사로 확인된 사고는 '있었다'로, 인과는 사망자 수가 맞을 때만 씁니다.
"""
import re
from collections import Counter
from contextlib import nullcontext
from datetime import date

from pydantic import BaseModel

from app.agents.evidence import Evidence, Trace
from app.agents.llm import DEFAULT_MODEL, make_client
from app.agents.writing import write_with_evidence
from app.reports.agent_cases import OFFICIAL_TYPES
from app.reports.agent_generation import _judgment_check
from app.reports.agent_patterns import work_keyword
from app.reports.agent_statistics import QUARTER_MONTHS, SCOPES, _quarter, industry_scope
from app.reports.home_issues import casualties

MAX_TARGETS = 6
MIN_TARGET_CHANGE = 5
MIN_SCOPE_RATE = 20
MAX_NEWS = 3
MAX_SIREN_EXAMPLES = 3
NEWS_FEEDS = ("NAVER_NEWS", "WEB_NEWS", "NEWS_VERDICT", "MOEL_PRESS")
# 공식 통계 유형을 기사 제목에서 찾을 단어입니다.
TYPE_WORDS = {
    "떨어짐": "추락|떨어져|떨어짐", "끼임": "끼임|끼여|끼어|협착", "부딪힘": "부딪|충돌|치여", "물체에 맞음": "맞아|맞음|낙하",
    "깔림·뒤집힘": "깔려|깔림|전도|뒤집", "무너짐": "붕괴|무너", "화재·폭발·파열": "화재|폭발|파열", "감전": "감전",
    "산소결핍": "질식|산소", "화학물질 누출·접촉": "누출|중독|화학물질", "빠짐·익사": "익사|빠져", "이상온도 접촉": "화상|온열",
}
SCOPE_WORDS = {"construction": "공사|건설|현장", "manufacturing": "공장|제조|생산"}
# 지역 항목은 유형을 모르므로 사고를 뜻하는 단어 전체로 찾습니다.
ANY_ACCIDENT = "|".join([*TYPE_WORDS.values(), "사망|숨져|숨진|참사|중대재해"])
PAST_YEAR = re.compile(r"(20\d{2})년")
# 판결 단계(선고·확정) 보도는 대개 지난해 이전 사고라 올해 증가의 설명으로 쓰지 않습니다(송치·기소까지는 씀).
SENTENCED = re.compile(r"확정|선고|징역|무죄|집행유예|판결|파기")


def _signed(value):
    return f"{value:+}"


def _rate_text(change):
    return f"({change['rate']:+}%)" if change["rate"] is not None else ""


def _period(statistics):
    basis = statistics["basis"]
    return f"{basis['year']}년 1~{basis['quarter'] * 3}월"


def _change_sentence(label, change):
    direction = "늘었다" if change["change"] > 0 else "줄었다" if change["change"] < 0 else "같다"
    return (f"{label} 사고사망은 {change['current']}명으로 전년 같은 기간 {change['previous']}명보다 "
            f"{abs(change['change'])}명{_rate_text(change)} {direction}.")


def overview_cards(statistics, as_of):
    """화면 카드 ①~⑤입니다. 문장(lines)과 그래프 데이터(data)를 코드가 만듭니다."""

    period, overall = _period(statistics), statistics["overall"]
    forecast = overall["forecast"]
    year_lines = [_change_sentence(f"{period} 전체", overall["year_to_date"])]

    if forecast["this_year"]:
        this = forecast["this_year"]
        year_lines.append(f"예년 분기 비율로 보면 {statistics['basis']['year']}년 전체는 {this['low']}~{this['high']}명으로 예상된다.")

    if forecast["next_year"]:
        nxt = forecast["next_year"]
        year_lines.append(f"최근 연간 변동 폭을 적용하면 다음 해는 {nxt['low']}~{nxt['high']}명 범위다.")

    industries = []

    for scope in ("construction", "manufacturing", "other"):
        items = sorted((item for item in statistics["accident_types"][scope] if item["year_to_date"]),
                       key=lambda item: (-item["year_to_date"]["current"], item["name"]))[:2]
        label = SCOPES[scope] if scope != "other" else "그 밖의 업종"
        industries.append({"scope": scope, "label": label,
                           "lines": [_change_sentence(f"{label} {item['name']}", item["year_to_date"]) for item in items]})

    rankings = {}

    for key, label in (("accident_types", "유형"), ("industries", "업종"), ("regions", "지역")):
        ranking = statistics["rankings"][key]
        rankings[key] = {"label": label, "rising": ranking["rising"][:3], "falling": ranking["falling"][:3]}

    upcoming = _quarter(as_of) % 4 + 1 if as_of else None
    season = []

    if upcoming:
        ranked = sorted((item for item in statistics["accident_types"]["all"] if item["seasonality"]),
                        key=lambda item: (-item["seasonality"]["shares"][upcoming - 1], item["name"]))[:3]
        season = [f"{QUARTER_MONTHS[upcoming]}에는 예년 기준 {item['name']} 사망의 "
                  f"{item['seasonality']['shares'][upcoming - 1]}%가 발생했다." for item in ranked]

    average = overall["severity"]
    severe = sorted((item for item in statistics["accident_types"]["all"]
                     if item["severity"] and average and item["severity"]["accidents"] >= 10
                     and item["severity"]["per_accident"] >= average["per_accident"] * 1.2),
                    key=lambda item: -item["severity"]["per_accident"])
    severe_lines = [f"{item['name']}은 사고 1건당 {item['severity']['per_accident']}명이 사망했다"
                    f"(사고 {item['severity']['accidents']}건, 사망 {item['severity']['fatalities']}명)." for item in severe]

    if severe_lines and average:
        severe_lines.append(f"전체 평균은 사고 1건당 {average['per_accident']}명 사망이다.")

    return {
        "year": {"title": "올해 한눈에", "lines": year_lines,
                 "data": {"quarterly": overall["quarterly"], "annual": overall["annual"], "forecast": forecast}},
        "industries": {"title": "업종별 주력 위험", "groups": industries},
        "rankings": {"title": "늘어난 곳, 줄어든 곳", "groups": rankings},
        "season": {"title": f"다가오는 분기({QUARTER_MONTHS[upcoming]})에 많아지는 유형" if upcoming else "계절별 유형",
                   "lines": season},
        "severe": {"title": "한 번 나면 큰 유형", "lines": severe_lines},
    }


def _decomposition(change):
    """사망 증감을 사고 건수 변화와 사고 1건당 사망 변화로 나눠 봅니다."""

    accidents = change.get("accidents")

    if not accidents or not accidents["current"] or not accidents["previous"]:
        return None

    per_now = round(change["current"] / accidents["current"], 2)
    per_before = round(change["previous"] / accidents["previous"], 2)

    if change["change"] > 0 and accidents["change"] <= 0:
        driver = "규모"
    elif change["change"] < 0 and accidents["change"] >= 0:
        driver = "규모"
    elif abs(accidents["change"]) >= abs(change["change"]) * 0.7:
        driver = "건수"
    else:
        driver = "건수와 규모"

    return {"accidents_now": accidents["current"], "accidents_before": accidents["previous"],
            "per_now": per_now, "per_before": per_before, "driver": driver}


def explain_targets(statistics):
    """이유를 붙일 항목을 고릅니다(유형 증가 상위·감소 1위, 업종 안 급증 유형, 지역 증가 1위)."""

    targets = []
    entries = {item["name"]: item for item in statistics["accident_types"]["all"]}
    ranking = statistics["rankings"]["accident_types"]

    for summary in ranking["rising"][:2] + ranking["falling"][:1]:
        if abs(summary["change"]) >= MIN_TARGET_CHANGE:
            item = entries[summary["name"]]
            contributions = {scope: next((entry["year_to_date"]["change"] for entry in statistics["accident_types"][scope]
                                          if entry["name"] == item["name"] and entry["year_to_date"]), 0)
                             for scope in ("construction", "manufacturing", "other")}
            targets.append({"kind": "type", "label": item["name"], "official_type": item["name"], "scope": "all",
                            "change": item["year_to_date"], "contributions": contributions})

    for scope in ("construction", "manufacturing"):
        rising = sorted((item for item in statistics["accident_types"][scope]
                         if item["year_to_date"] and item["year_to_date"]["rate"] is not None
                         and item["year_to_date"]["rate"] >= MIN_SCOPE_RATE
                         and item["year_to_date"]["change"] >= MIN_TARGET_CHANGE),
                        key=lambda item: -item["year_to_date"]["change"])[:1]
        targets += [{"kind": "scope_type", "label": f"{SCOPES[scope]} {item['name']}", "official_type": item["name"],
                     "scope": scope, "change": item["year_to_date"]} for item in rising]

    regions = {item["name"]: item for item in statistics["regions"]}
    rising_regions = [summary for summary in statistics["rankings"]["regions"]["rising"]
                      if summary["change"] >= MIN_TARGET_CHANGE][:1]
    targets += [{"kind": "region", "label": summary["name"], "region": summary["name"],
                 "change": regions[summary["name"]]["year_to_date"]} for summary in rising_regions]

    for target in targets:
        target["decomposition"] = _decomposition(target["change"])

    return targets[:MAX_TARGETS]


def _target_lines(target, period):
    change, parts = target["change"], target.get("decomposition")
    lines = [_change_sentence(f"{period} {target['label']}", change)]

    if parts:
        lines.append(f"사고 건수는 {parts['accidents_before']}건에서 {parts['accidents_now']}건, 사고 1건당 사망은 "
                     f"{parts['per_before']}명에서 {parts['per_now']}명이 됐다.")
        lines.append({"규모": "사망 변화는 사고 건수보다 사고 1건당 사망 변화에서 나왔다(대형 사고 영향).",
                      "건수": "사망 변화는 주로 사고 건수 변화에서 나왔다.",
                      "건수와 규모": "사망 변화에는 사고 건수와 사고 1건당 사망이 함께 작용했다."}[parts["driver"]])

    if target.get("contributions"):
        lines.append("업종별 증감: " + ", ".join(
            f"{SCOPES[scope] if scope != 'other' else '그 밖의 업종'} {_signed(value)}명"
            for scope, value in target["contributions"].items()))

    return lines


def load_type_sirens(connection, official_type, start, end):
    names = [name for name, target in OFFICIAL_TYPES.items() if target == official_type]

    if not names:
        return []

    rows = connection.execute(
        """
        SELECT s.id, s.accident_date, s.industry, s.region, s.description
        FROM public.sirens s JOIN public.accident_types t ON t.id = s.accident_type_id
        WHERE t.name = ANY(%s) AND s.accident_date BETWEEN %s AND %s
        ORDER BY s.accident_date DESC, s.id
        """,
        (names, start, end),
    ).fetchall()
    return [dict(zip(("siren_id", "accident_date", "industry", "region", "description"), row)) for row in rows]


def load_news(connection, pattern, start, end, place=None, *, place_in_title=False):
    """같은 기간 보도 중 유형 단어(와 지역·업종 단어)가 있는 것을 사망자 수 순으로 고릅니다.

    지역은 제목에 있어야 합니다('대전지법'처럼 본문에만 스친 지역은 다른 사고일 때가 많음).
    기사 첫머리가 통계 연도보다 앞선 해의 사고를 다루면(지난 사고의 판결 등) 뺍니다.
    """

    rows = connection.execute(
        """
        SELECT d.document_id, f.code, d.published_date, d.title, left(coalesce(d.body_text, ''), 700), d.source_url
        FROM public.source_document d JOIN public.source_feed f USING (feed_id)
        WHERE f.code = ANY(%s) AND d.published_date BETWEEN %s AND %s
          AND concat(d.title, ' ', left(coalesce(d.body_text, ''), 300)) ~ %s
          AND (%s::text IS NULL OR (CASE WHEN %s THEN d.title
                                         ELSE concat(d.title, ' ', left(coalesce(d.body_text, ''), 700)) END) ~ %s)
        """,
        (list(NEWS_FEEDS), start, end, pattern, place, place_in_title, place),
    ).fetchall()
    found = []

    for document_id, feed, published, title, body, url in rows:
        years = [int(year) for year in PAST_YEAR.findall(f"{title} {body[:200]}")]

        if (years and min(years) < start.year) or SENTENCED.search(title):
            continue

        deaths, injuries = casualties(f"{title} {body}")
        found.append({"document_id": document_id, "feed": feed, "published_date": published, "title": title,
                      "body": body, "source_url": url, "deaths": deaths, "injuries": injuries})

    return sorted(found, key=lambda item: (-item["deaths"], -(item["published_date"].toordinal()), item["document_id"]))[:MAX_NEWS]


def _clip(text, limit):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def target_evidence(connection, statistics, target, index, as_of):
    """설명 대상 하나의 근거(통계 분해·사이렌 사례·관련 보도)를 만듭니다."""

    start = date(statistics["basis"]["year"], 1, 1)
    end = date.fromisoformat(statistics["basis"]["period"]["end"])
    found = [Evidence(evidence_id=f"target:{index}", kind="statistics",
                      title=f"고용노동부 사고사망 통계 · {target['label']} ({_period(statistics)} 잠정)",
                      text="\n".join(_target_lines(target, _period(statistics))))]

    # 줄어든 항목은 개별 사고 사례가 감소를 설명하지 못하므로 건수·규모 분해와 업종별 증감만 씁니다.
    if target.get("official_type") and target["change"]["change"] > 0:
        sirens = [item for item in load_type_sirens(connection, target["official_type"], start, end)
                  if target["scope"] == "all" or industry_scope(item["industry"]) == target["scope"]]

        if sirens:
            words = Counter(filter(None, (work_keyword(item["description"]) for item in sirens)))
            lines = [f"{start}~{end} 공개 사이렌 {target['label']} 사고 {len(sirens)}건"
                     + (" · 작업별: " + ", ".join(f"{word} {count}건" for word, count in words.most_common(4)) if words else "")]
            lines += [f"사례({item['accident_date']}): {_clip(item['description'], 120)}" for item in sirens[:MAX_SIREN_EXAMPLES]]
            found.append(Evidence(evidence_id=f"sirens:{index}", kind="pattern",
                                  title=f"공개 사이렌 사고 · {target['label']}(공개 사이렌 사고 기준)", text="\n".join(lines)))

    # 줄어든 항목에 개별 사고 보도를 붙이면 감소를 설명하지 못하므로, 보도는 늘어난 항목에만 찾습니다.
    news = []

    if target["change"]["change"] > 0:
        pattern = TYPE_WORDS.get(target.get("official_type"), ANY_ACCIDENT)
        place = target.get("region") or SCOPE_WORDS.get(target.get("scope"))
        news = load_news(connection, pattern, start, as_of, place, place_in_title=bool(target.get("region")))

    for item in news:
        found.append(Evidence(evidence_id=f"news:{item['document_id']}", kind="news",
                              title=f"{'판결·수사 기사' if item['feed'] == 'NEWS_VERDICT' else '보도'} · {item['title']}",
                              text=f"보도일 {item['published_date']}\n{_clip(item['body'], 600)}", source_url=item["source_url"],
                              metadata={"published_date": str(item["published_date"]), "deaths": item["deaths"]}))

    return found


OVERVIEW_GOAL = """안전 담당자가 읽는 올해 사고사망 통계 분석을 보고서체 평서문("~다")으로 쓴다. 비유·수사적 표현을 쓰지 않는다.
숫자는 근거에 적힌 그대로 쓴다. 통계에 없는 원인(단속, 경기, 정책 효과 등)은 추정하지 않는다.
- summary: 맨 위 요약 3개. 올해 전체 흐름, 가장 눈에 띄는 변화와 그 이유, 담당자가 이번 분기에 주목할 점을 한 문장씩 쓴다.
  각 문장은 숫자 하나 이상을 담고 stat:overview나 target:<번호> 근거를 인용한다.
- reasons: 설명 대상(target:<번호>)마다 이유 1개(1~3문장). category에는 대상 이름을 근거 제목에 적힌 그대로 쓴다.
  다음 순서로 확인된 것만 쓴다:
  ① 건수·규모: 사망 변화가 사고 건수에서 나왔는지, 사고 1건당 사망(대형 사고)에서 나왔는지
  ② 업종: 변화가 어느 업종에서 나왔는지(업종별 증감이 있을 때)
  ③ 사례: 공개 사이렌 사례가 어떤 작업에서 났는지("공개 사례에서는"을 붙인다)
  ④ 보도: 통계 기간(근거 제목의 '1~○월') 안에 난 사고를 다룬 보도만 쓴다. 보도일이 아니라 사고가 난 때를 본문에서 확인하고,
     통계 기간 밖의 사고는 쓰지 않는다. 해당하는 보도가 있으면 그 사고를 "~ 사고가 있었다"로 쓴다. 보도의 사망자 수가 통계 증가분을 설명할 만큼
     클 때만 "이 사고가 증가에 영향을 줬다"고 쓴다. 보도가 없으면 ④를 쓰지 않는다.
- 근거가 없는 대상은 reasons에서 빼고 gaps에 쓴다."""


class Finding(BaseModel):
    text: str
    evidence_ids: list[str]


class Reason(BaseModel):
    category: str
    text: str
    evidence_ids: list[str]


class OverviewWriting(BaseModel):
    summary: list[Finding]
    reasons: list[Reason]
    gaps: list[str]


def _cards_evidence(statistics, cards):
    lines = [line for key in ("year", "season", "severe") for line in cards[key]["lines"]]
    lines += [line for group in cards["industries"]["groups"] for line in group["lines"]]
    return Evidence(evidence_id="stat:overview", kind="statistics",
                    title=f"고용노동부 사고사망 통계 요약 ({_period(statistics)} 잠정)", text="\n".join(lines))


def build_overview(connection, statistics, as_of, *, client=None, model=DEFAULT_MODEL):
    """통계 분석 화면 전체를 만듭니다.

    출력: {"basis", "cards", "targets": [{label, kind, lines, evidence_ids}], "summary": [...],
           "reasons": {대상 이름: {"text", "evidence_ids"}}, "evidence": {근거 ID: 근거}, "dropped": [...]}
    """

    cards = overview_cards(statistics, as_of)
    targets = explain_targets(statistics)
    trace = Trace(evidence={})
    trace.evidence["stat:overview"] = _cards_evidence(statistics, cards)
    target_ids = []

    for index, target in enumerate(targets, 1):
        items = target_evidence(connection, statistics, target, index, as_of)
        target_ids.append([item.evidence_id for item in items])
        trace.evidence.update({item.evidence_id: item for item in items})

    state = {"subject": {"kind": "statistics_overview", "basis": statistics["basis"],
                         "targets": [f"target:{index} {target['label']}" for index, target in enumerate(targets, 1)]},
             "trace": trace, "assessments": []}

    with nullcontext(client) if client else make_client(model) as active:
        writing, dropped = write_with_evidence(active, model, OVERVIEW_GOAL, state, OverviewWriting,
                                               extra_check=_judgment_check, drop_unknown_ids=True)

    cited = {key for item in writing.summary + writing.reasons for key in item.evidence_ids}
    return {
        "basis": statistics["basis"], "cards": cards,
        "targets": [{"label": target["label"], "kind": target["kind"],
                     "lines": _target_lines(target, _period(statistics)), "evidence_ids": ids}
                    for target, ids in zip(targets, target_ids)],
        "summary": [item.model_dump() for item in writing.summary],
        "reasons": {item.category: {"text": item.text, "evidence_ids": item.evidence_ids} for item in writing.reasons},
        "gaps": writing.gaps, "dropped": dropped,
        "evidence": {key: trace.evidence[key].model_dump() for key in sorted(cited) if key in trace.evidence},
    }
