"""에이전트 모드의 '재해 통계와 전망' 내용을 만듭니다(화면 배치는 프론트가 정함).

A. 숫자 데이터(코드): 기준 정보, 올해 누적(전체·유형·업종), 분기 추이, 증감 순위, 계절성, 전망, 사고 1건당 사망.
   공식 사고사망 통계(agent_statistics)를 그래프에 바로 쓸 수 있게 묶습니다.
B. AI 분석(모델): 그래프 숫자를 되풀이하지 않고 '왜'와 '그래서 무엇을'만 씁니다.
   1) flow: 올해 흐름을 만든 것(업종×유형 기여, 건수·규모 분해)
   2) notable: 눈에 띄는 변화와 그 이유(건수·규모, 업종별 증가분, 공개 사이렌 사례, 같은 기간 기사)
   3) prepare: 다가오는 분기에 대비할 것(계절성 + 올해 흐름 + 사이렌 작업)
   4) outlook: 전망이 뜻하는 것(남은 기간 범위, 사고 1건당 사망)
   근거는 코드가 모으고, 문장마다 근거·숫자 검사를 받습니다. 통계에 없는 원인은 추정하지 않습니다.
통계는 분기마다 바뀌므로 '오늘의' 표현 없이 기준 분기를 함께 넘깁니다.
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


def _notable_draft(target):
    """눈에 띄는 변화의 첫 문장 초안(건수·규모 분해)과 업종 증가분 구절입니다."""

    change, parts = target["change"], target.get("decomposition")

    if not parts:
        return ""

    before, now = parts["accidents_before"], parts["accidents_now"]
    deaths = f"사망이 {change['previous']}명에서 {change['current']}명으로 {'늘었다' if change['change'] > 0 else '줄었다'}"

    if parts["driver"] == "규모":
        accidents = (f"사고 수는 {now}건으로 같은데" if now == before
                     else f"사고 수가 {before}건에서 {now}건으로 {'줄었는데' if now < before else '늘었는데'}")
        text = f"{target['label']}은 {accidents} {deaths}."
    elif parts["driver"] == "건수":
        text = (f"{target['label']}은 사고 1건당 사망은 같고 사고 자체가 {before}건에서 "
                f"{now}건으로 {'늘었다' if now > before else '줄었다'}.")
    else:
        per = "늘어" if parts["per_now"] > parts["per_before"] else "줄어" if parts["per_now"] < parts["per_before"] else "그대로여서"
        text = (f"{target['label']}은 사고가 {before}건에서 {now}건으로 {'늘고' if now > before else '줄고'}, "
                f"사고 1건당 사망도 {parts['per_before']}명에서 {parts['per_now']}명으로 {per} {deaths}.")

    top = max((target.get("contributions") or {}).items(), key=lambda pair: pair[1], default=None)

    if top and top[1] > 0 and change["change"] > 0:
        portion = "대부분" if top[1] >= change["change"] * 0.7 else "일부"
        text += f" 증가분 {portion}({_signed(top[1])}명)이 {_scope_label(top[0])}이다."

    return text


def _target_lines(target, period):
    change, parts = target["change"], target.get("decomposition")
    lines = [_change_sentence(f"{period} {target['label']}", change)]
    draft = _notable_draft(target)

    if parts:
        lines.append(f"사고 건수는 {parts['accidents_before']}건에서 {parts['accidents_now']}건, 사고 1건당 사망은 "
                     f"{parts['per_before']}명에서 {parts['per_now']}명이 됐다.")
        lines.append({"규모": "사망 변화는 사고 건수보다 사고 1건당 사망 변화에서 나왔다(대형 사고 영향).",
                      "건수": "사망 변화는 주로 사고 건수 변화에서 나왔다.",
                      "건수와 규모": "사망 변화에는 사고 건수와 사고 1건당 사망이 함께 작용했다."}[parts["driver"]])

    if draft:
        lines.append("초안: " + draft)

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


def _upcoming_quarter(as_of):
    return _quarter(as_of) % 4 + 1


def overview_data(statistics, as_of):
    """A. 그래프에 쓸 숫자 묶음입니다(모델 없음)."""

    def ytd(item):
        change = item["year_to_date"]
        return change and {**change, "decomposition": _decomposition(change)}

    def series(item):
        return {"name": item["name"], "year_to_date": ytd(item), "quarterly": item["quarterly"],
                "seasonality": item["seasonality"], "forecast": item["forecast"], "severity": item["severity"]}

    overall = statistics["overall"]
    quarterly = overall["quarterly"]
    last, previous = (quarterly[-1], quarterly[-2]) if len(quarterly) > 1 else (None, None)
    quarter_change = None

    if last and previous:
        quarter_change = {"current": last["fatalities"], "previous": previous["fatalities"],
                          "change": last["fatalities"] - previous["fatalities"],
                          "rate": round((last["fatalities"] - previous["fatalities"]) / previous["fatalities"] * 100, 1)
                          if previous["fatalities"] >= 10 else None}

    return {
        "basis": statistics["basis"],
        "overall": {**series(overall), "quarter_change": quarter_change},
        "accident_types": {scope: [series(item) for item in items] for scope, items in statistics["accident_types"].items()},
        "industries": [series(item) for item in statistics["industries"]],
        "regions": [series(item) for item in statistics["regions"]],
        "rankings": statistics["rankings"],
        "upcoming_quarter": {"quarter": _upcoming_quarter(as_of), "months": QUARTER_MONTHS[_upcoming_quarter(as_of)]},
        "severity_average": overall["severity"],
    }


def _contributions(statistics, limit=5):
    """올해 전체 증감에 크게 기여한 업종×유형 조합입니다(증감 절댓값 순)."""

    found = []

    for scope in ("construction", "manufacturing", "other"):
        label = SCOPES[scope] if scope != "other" else "그 밖의 업종"
        found += [(label, item["name"], item["year_to_date"]) for item in statistics["accident_types"][scope]
                  if item["year_to_date"] and item["year_to_date"]["change"]]

    return sorted(found, key=lambda entry: -abs(entry[2]["change"]))[:limit]


def _driver_phrase(parts, change):
    """건수·규모 분해를 한 구절로 바꿉니다."""

    if not parts:
        return ""

    head = (f"사고 건수 {parts['accidents_before']}건→{parts['accidents_now']}건, "
            f"사고 1건당 사망 {parts['per_before']}명→{parts['per_now']}명")

    if parts["driver"] == "건수":
        return f"{head}: 사고 1건당 사망은 그대로여서 사고 자체가 {'늘었다' if change > 0 else '줄었다'}."

    if parts["driver"] == "규모":
        return f"{head}: 사고 수는 그대로이거나 줄었는데 한 번에 여러 명이 숨진 사고 때문에 사망이 {'늘었다' if change > 0 else '줄었다'}."

    return f"{head}: 사고 건수와 사고 1건당 사망이 함께 변했다."


def _scope_label(scope):
    return SCOPES[scope] if scope != "other" else "그 밖의 업종"


def flow_evidence(statistics):
    """1) 올해 흐름: 전체 증감, 같은 방향 기여 1위(업종×유형)와 그 건수·규모 분해, 반대 방향 업종과 그 안에서 반대로 움직인 유형."""

    period, overall = _period(statistics), statistics["overall"]["year_to_date"]

    if not overall:
        # 올해 전체 누적이 없으면(통계 표가 비거나 합계 행 누락) 흐름을 쓸 수 없어, 배치가 직전 분석을 유지하게 합니다.
        raise ValueError("올해 전체 사고사망 누적이 없어 통계 분석을 쓸 수 없습니다.")

    sign = 1 if overall["change"] >= 0 else -1
    lines = [_change_sentence(f"{period} 전체", overall)]
    same = [(scope, item) for scope in ("construction", "manufacturing", "other")
            for item in statistics["accident_types"][scope]
            if item["year_to_date"] and item["year_to_date"]["change"] * sign > 0]

    if same:
        scope, item = max(same, key=lambda pair: abs(pair[1]["year_to_date"]["change"]))
        change = item["year_to_date"]
        share = round(abs(change["change"]) / abs(overall["change"]) * 100) if overall["change"] else 0
        lines.append(f"가장 큰 기여: {_scope_label(scope)} {item['name']} {_signed(change['change'])}명"
                     f"(전체 {_signed(overall['change'])}명 중 {share}%). "
                     + _driver_phrase(_decomposition(change), change["change"]))

    for industry in statistics["industries"]:
        change = industry["year_to_date"]
        scope = {"건설업": "construction", "제조업": "manufacturing"}.get(industry["name"])

        if not change or not scope or change["change"] * sign >= 0 or abs(change["change"]) < MIN_TARGET_CHANGE:
            continue

        moving = sorted((item for item in statistics["accident_types"][scope]
                         if item["year_to_date"] and item["year_to_date"]["change"] * sign < 0),
                        key=lambda item: -abs(item["year_to_date"]["change"]))[:2]
        lines.append(f"반대 방향 업종: {industry['name']} 전체 {_signed(change['change'])}명. 업종 안에서 반대로 움직인 유형: "
                     + ", ".join(f"{item['name']} {_signed(item['year_to_date']['change'])}명" for item in moving))

    draft = _flow_draft(statistics, overall, same, sign)

    if draft:
        lines.append("초안: " + draft)

    return Evidence(evidence_id="flow", kind="statistics", title=f"고용노동부 사고사망 통계 · 올해 흐름 ({period} 잠정)",
                    text="\n".join(lines))


def _flow_draft(statistics, overall, same, sign):
    """목표 문장 형태의 흐름 초안입니다. 모델은 이 초안을 기본으로 씁니다."""

    if not same:
        return ""

    scope, item = max(same, key=lambda pair: abs(pair[1]["year_to_date"]["change"]))
    change, parts = item["year_to_date"], _decomposition(item["year_to_date"])
    word = "감소" if sign < 0 else "증가"
    share = round(abs(change["change"]) / abs(overall["change"]) * 100) if overall["change"] else 0
    lead = "대부분은" if share >= 50 else f"{share}%는"
    text = (f"올해 사고사망 {word}({_signed(overall['change'])}명)의 {lead} {_scope_label(scope)} {item['name']}"
            f"({_signed(change['change'])}명)에서 나왔고")

    if parts and parts["driver"] == "건수":
        text += f", 사고 1건당 사망은 그대로여서 {item['name']} 사고 자체가 {'줄었다' if sign < 0 else '늘었다'}."
    elif parts and parts["driver"] == "규모":
        text += ", 사고 수보다 한 번에 여러 명이 숨진 사고의 영향이 컸다."
    else:
        text += "."

    for industry in statistics["industries"]:
        ytd = industry["year_to_date"]
        scope = {"건설업": "construction", "제조업": "manufacturing"}.get(industry["name"])

        if ytd and scope and ytd["change"] * sign < 0 and abs(ytd["change"]) >= MIN_TARGET_CHANGE:
            moving = sorted((entry for entry in statistics["accident_types"][scope]
                             if entry["year_to_date"] and entry["year_to_date"]["change"] * sign < 0),
                            key=lambda entry: -abs(entry["year_to_date"]["change"]))[:2]
            names = "과 ".join(f"{entry['name']}({_signed(entry['year_to_date']['change'])}명)" for entry in moving)
            text += (f" 반면 {industry['name']}은 {names}이 {'늘어' if sign < 0 else '줄어'} 업종 전체로 "
                     f"{_signed(ytd['change'])}명이었다.")
            break

    return text


def prepare_evidence(connection, statistics, as_of):
    """3) 다가오는 분기: 그 분기 비중 상위 3개 유형 중, 올해 어느 업종에서든 늘어난 첫 유형과 그 업종 증감·올해 사이렌 작업."""

    upcoming = _upcoming_quarter(as_of)
    seasonal = sorted((item for item in statistics["accident_types"]["all"] if item["seasonality"]),
                      key=lambda item: (-item["seasonality"]["shares"][upcoming - 1], item["name"]))
    chosen = None

    for rank, item in enumerate(seasonal[:3], 1):
        rising = sorted(((scope, entry) for scope in ("construction", "manufacturing", "other")
                         for entry in statistics["accident_types"][scope]
                         if entry["name"] == item["name"] and entry["year_to_date"] and entry["year_to_date"]["change"] > 0),
                        key=lambda pair: -pair[1]["year_to_date"]["change"])

        if rising:
            chosen = (rank, item, *rising[0])
            break

    if chosen is None:
        return []

    rank, item, scope, entry = chosen
    share = item["seasonality"]["shares"][upcoming - 1]
    lines = [f"{QUARTER_MONTHS[upcoming]}에는 예년 {item['name']} 사망의 {share}%(약 {round(share)}%)가 발생했다"
             f"({QUARTER_MONTHS[upcoming]} 비중 {rank}위 유형).",
             "올해 " + _change_sentence(f"{_scope_label(scope)} {item['name']}", entry["year_to_date"])]
    found = [Evidence(evidence_id="prepare", kind="statistics",
                      title=f"고용노동부 사고사망 통계 · 다가오는 분기({QUARTER_MONTHS[upcoming]}) ({_period(statistics)} 잠정)",
                      text="\n".join(lines))]
    start = date(statistics["basis"]["year"], 1, 1)
    sirens = [siren for siren in load_type_sirens(connection, item["name"], start, as_of)
              if industry_scope(siren["industry"]) == scope]
    words = Counter(filter(None, (work_keyword(siren["description"]) for siren in sirens)))

    work = "·".join(word for word, _ in words.most_common(2))
    direction = "늘어" if entry["year_to_date"]["change"] > 0 else "줄어"
    found[0] = found[0].model_copy(update={"text": found[0].text + (
        f"\n초안: {QUARTER_MONTHS[upcoming]}은 예년 {item['name']} 사망의 {round(share)}%가 몰린 시기다. 올해 {_scope_label(scope)} "
        f"{item['name']}은 이미 전년보다 {direction}({_signed(entry['year_to_date']['change'])}명), "
        + (f"{work} 작업 점검이 우선이다." if work else "이 유형의 작업 점검이 우선이다."))})

    if words:
        found.append(Evidence(evidence_id="prepare:sirens", kind="pattern",
                              title=f"공개 사이렌 사고 · 올해 {_scope_label(scope)} {item['name']}(공개 사이렌 사고 기준)",
                              text=f"공개 사이렌 {_scope_label(scope)} {item['name']} 사고 {len(sirens)}건 · 작업별: "
                                   + ", ".join(f"{word} {count}건" for word, count in words.most_common(5))))

    return found


def outlook_evidence(statistics):
    """4) 전망: 남은 기간 추가 범위와, 사고 1건당 사망이 가장 큰 유형 하나."""

    basis, overall = statistics["basis"], statistics["overall"]
    lines = []
    this_year = overall["forecast"]["this_year"]

    if this_year and basis["quarter"] < 4:
        rest = basis["quarter"] + 1
        lines.append(f"예년 분기 비율이면 {rest}분기({QUARTER_MONTHS[rest]})부터 연말까지 {this_year['low'] - this_year['year_to_date']}~"
                     f"{this_year['high'] - this_year['year_to_date']}명이 더 발생한다(연간 {this_year['low']}~{this_year['high']}명).")

    average = overall["severity"]
    severe = [item for item in statistics["accident_types"]["all"]
              if item["severity"] and average and item["severity"]["accidents"] >= 10]

    if severe:
        top = max(severe, key=lambda item: item["severity"]["per_accident"])
        lines.append(f"사고 1건당 사망이 가장 큰 유형은 {top['name']}로 {top['severity']['per_accident']}명이다"
                     f"(전체 평균 {average['per_accident']}명).")

        if this_year and basis["quarter"] < 4:
            rest = basis["quarter"] + 1
            when = "4분기에" if rest == 4 else f"{rest}분기부터 연말까지"
            lines.append(f"초안: 예년 비율이면 {when} {this_year['low'] - this_year['year_to_date']}~"
                         f"{this_year['high'] - this_year['year_to_date']}명이 더 발생한다. {top['name']}은 사고 1건당 "
                         f"{top['severity']['per_accident']}명이 사망하는 유형이라, 한 건이 전망 범위를 크게 흔들 수 있다.")

    return Evidence(evidence_id="outlook", kind="statistics", title=f"고용노동부 사고사망 통계 · 전망 ({_period(statistics)} 잠정)",
                    text="\n".join(lines))


OVERVIEW_GOAL = """안전 담당자가 읽는 사고사망 통계 분석을 단정한 보고서체 평서문("~다")으로 쓴다. 분량은 필요한 만큼 쓰되,
읽을 것이 없는 문장(숫자 되읽기, 당부, 흐린 표현, 같은 말 반복)은 한 문장도 넣지 않는다.
근거의 '초안:' 줄은 코드가 계산으로 만든 문장이다. 각 항목은 초안을 그대로 쓰고, 어색한 조사만 고친다.
초안에 없는 문장은 notable의 이유(공개 사이렌 사례, 통계 기간 안에 난 사고의 보도)를 한 문장 덧붙일 때만 쓴다.
숫자는 근거에 적힌 그대로 쓰고, 통계에 없는 원인(단속, 경기, 정책 효과 등)은 추정하지 않는다.
- flow: flow 근거의 '가장 큰 기여'와 그 분해, '반대 방향 업종'을 엮는다.
  목표: "올해 사고사망 감소(−91명)의 대부분은 건설업 떨어짐(−54명)에서 나왔고, 사고 1건당 사망은 그대로여서 추락 사고 자체가 줄었다.
  반면 제조업은 화재·폭발과 끼임이 늘어 업종 전체로 +13명이었다."
- notable: 2개. target 근거마다 건수·규모 분해와 그 이유(업종별 증가분, 공개 사이렌 사례, 통계 기간 안에 난 사고의 보도)를 쓴다.
  같은 사고나 같은 원인을 두 항목에 쓰지 않는다. category는 대상 이름 그대로. 보도의 사망자 수가 증가분을 설명할 만큼일 때만 원인이라고 쓴다.
  목표: "화재·폭발·파열은 사고 수가 21건에서 17건으로 줄었는데 사망이 26명에서 38명으로 늘었다. 3월 대전 안전공업 화재(14명 사망)처럼
  한 번에 여러 명이 숨진 사고가 원인이다." / "깔림·뒤집힘은 사고 1건당 사망은 같고 사고 자체가 30건에서 41건으로 늘었다.
  증가분 대부분(+10명)이 제조업이고, 공개 사례에서는 지게차 사고가 8건으로 가장 많았다."
- prepare: prepare 근거의 유형 하나로, 시기 → 올해 흐름 → 할 일을 잇는다. 할 일의 작업은 prepare:sirens의 작업이나 그 시기 특성에서 고른다.
  목표: "1~3월은 예년 무너짐 사망의 31%가 몰린 시기다. 올해 건설업 무너짐은 이미 전년보다 늘어(+3명), 해빙기 굴착·석축 작업 점검이 우선이다."
- outlook: outlook 근거의 남은 범위와 사고 1건당 사망이 가장 큰 유형을 잇는다.
  목표: "예년 비율이면 4분기에 96~121명이 더 발생한다. 화재·폭발은 사고 1건당 1.52명이 사망하는 유형이라, 한 건이 전망 범위를 크게 흔들 수 있다."
- 근거가 없는 항목은 빈 배열로 두고 gaps에 쓴다."""


# prepare 말고는 쓰지 않을 당부 문장입니다.
ADVICE = re.compile(r"담당자는|살펴야|관리해야|주의해야|유의해야|점검해야")
# 정도를 흐리는 말입니다. 근거의 숫자로 얼마나인지 쓰게 합니다.
VAGUE = re.compile(r"주도했|주도하|두드러졌|두드러지|맞닿아|좌우했|좌우하")
# 그래프에 보이는 숫자를 읽어 주는 첫머리입니다('사고사망은 38명으로 전년 같은 기간보다 12명 늘었').
RESTATE = re.compile(r"사고사망은\s*\d+명으로\s*(?:전년\s*같은\s*기간\s*)?[^.]{0,20}(?:늘었|줄었)")


def _analysis_check(field, item, trace):
    """의미 없는 글자(당부, 정도를 흐리는 말, 그래프 숫자 다시 읽기)를 다시 쓰게 합니다. 분량은 제한하지 않습니다."""

    problem = _judgment_check(field, item, trace)

    if problem:
        return problem

    if field != "prepare" and ADVICE.search(item.text):
        return "당부 문장이 있습니다. 원인이나 의미만 쓰고 할 일은 prepare에만 쓰세요."

    vague = VAGUE.search(item.text)

    if vague:
        return f"'{vague.group(0)}'처럼 정도를 흐리는 말입니다. 근거의 숫자로 얼마나인지 쓰세요."

    if field == "prepare" and "담당자는" in item.text:
        return "prepare는 '담당자는' 없이 시기 → 올해 흐름 → 할 일이 이어지는 한 문장으로 쓰세요."

    if RESTATE.search(item.text):
        return "그래프에 보이는 증감을 다시 읽고 있습니다. 그 변화가 왜 생겼는지만 쓰세요."

    return None


class Finding(BaseModel):
    text: str
    evidence_ids: list[str]


class Notable(BaseModel):
    category: str
    text: str
    evidence_ids: list[str]


class OverviewAnalysis(BaseModel):
    flow: list[Finding]
    notable: list[Notable]
    prepare: list[Finding]
    outlook: list[Finding]
    gaps: list[str]


def build_overview(connection, statistics, as_of, *, client=None, model=DEFAULT_MODEL):
    """재해 통계와 전망 내용 전체입니다.

    출력: {"data": A 숫자 묶음, "analysis": {"flow", "notable": [{category, text, evidence_ids}], "prepare", "outlook"},
           "targets": [{label, kind}], "evidence": {근거 ID: 근거}, "gaps", "dropped"}
    """

    trace = Trace(evidence={})
    trace.evidence["flow"] = flow_evidence(statistics)
    trace.evidence["outlook"] = outlook_evidence(statistics)
    trace.evidence.update({item.evidence_id: item for item in prepare_evidence(connection, statistics, as_of)})
    # 눈에 띄는 변화는 늘어난 유형 2개로 좁힙니다(같은 사고가 업종·지역 항목에 되풀이되지 않게).
    targets = [target for target in explain_targets(statistics)
               if target["kind"] == "type" and target["change"]["change"] > 0][:2]

    for index, target in enumerate(targets, 1):
        trace.evidence.update({item.evidence_id: item for item in target_evidence(connection, statistics, target, index, as_of)})

    state = {"subject": {"kind": "statistics_overview", "basis": statistics["basis"],
                         "targets": [f"target:{index} {target['label']}" for index, target in enumerate(targets, 1)]},
             "trace": trace, "assessments": []}

    with nullcontext(client) if client else make_client(model) as active:
        analysis, dropped = write_with_evidence(active, model, OVERVIEW_GOAL, state, OverviewAnalysis,
                                                extra_check=_analysis_check, drop_unknown_ids=True)

    cited = {key for name in ("flow", "notable", "prepare", "outlook") for item in getattr(analysis, name)
             for key in item.evidence_ids}
    return {
        "data": overview_data(statistics, as_of),
        "analysis": {name: [item.model_dump() for item in getattr(analysis, name)]
                     for name in ("flow", "notable", "prepare", "outlook")},
        "targets": [{"label": target["label"], "kind": target["kind"]} for target in targets],
        "gaps": analysis.gaps, "dropped": dropped,
        "evidence": {key: trace.evidence[key].model_dump() for key in sorted(cited) if key in trace.evidence},
    }
