"""에이전트 브리핑의 공식 사고사망 통계 분석입니다(모델 없음, 숫자는 모두 코드가 계산).

원천은 중대재해 알림e에서 수집한 public.moel_fatal_accident_statistics입니다. 이 표는 연초부터 쌓인 분기 누적
(1~3월, 1~6월, 1~9월, 1~12월)이고, 확정치는 연간 값만 있습니다. 그래서 다음 기준으로 계산합니다.

- 분기 값: 같은 해 잠정 누적끼리 빼서 만듭니다(1~6월 누적 − 1~3월 누적 = 2분기). 잠정과 확정을 섞어 빼지 않습니다.
- 연간 값: 확정치가 있으면 확정치, 없으면 잠정 연간 누적입니다.
- 올해 증감: 올해 최신 누적을 전년 같은 기간 누적과 비교합니다(분기 하나보다 흔들림이 적음).
- 올해 연간 전망: 지난해들의 '연간 ÷ 같은 분기 누적' 비율(잠정끼리)의 최소~최대를 올해 누적에 곱한 범위입니다.
- 내년 전망: 완결된 해들의 전년 대비 비율 최소~최대를 올해 전망 가운데값에 곱한 범위입니다.
- 계절성: 완결된 해들에서 분기별 사망자가 연간의 몇 %였는지 평균입니다(어느 분기에 몰리는지).
- 연관성: 사고 유형별 분기 사망자 수의 피어슨 상관계수입니다. 함께 움직였다는 뜻일 뿐 원인 관계가 아닙니다.
- 고용노동부가 앞 분기 누적을 고쳐 분기 값이 음수가 되면 0으로 두고 adjusted 표시를 남깁니다.

숫자가 적은 항목은 증감률·전망·연관성을 내지 않습니다(1명 → 2명을 '100% 증가'로 과장하지 않기 위해).
사이렌(공개 사고 알림)은 전체 사고의 일부라 이 계산에 섞지 않습니다.
"""
import hashlib
import json
from collections import defaultdict
from datetime import date
from statistics import mean

# 증감률을 낼 최소 비교 기준(전년 같은 기간 사망자 수)과, 유형별 연간 전망·연관성을 낼 최소 사망자 수입니다.
MIN_RATE_BASE = 10
# 사고 1건당 사망자가 전체 평균의 이 배수 이상이고 사고가 이만큼 있으면 '한 번 나면 큰 유형'으로 봅니다.
SEVERE_RATIO = 1.2
MIN_SEVERITY_ACCIDENTS = 10
MIN_FORECAST_COUNT = 30
MIN_CORRELATION_TOTAL = 30
CORRELATION_THRESHOLD = 0.5
MIN_CORRELATION_POINTS = 8
TOP_N = 5
SCOPES = {"all": "전체 업종", "construction": "건설업", "manufacturing": "제조업", "other": "기타 업종"}
SOURCE_LABEL = "고용노동부 산업재해 사고사망 통계(중대재해 알림e)"


def load_rows(connection):
    """통계 표 전체를 읽습니다. 3천여 행이라 한 번에 읽어 메모리에서 계산합니다."""

    rows = connection.execute(
        """
        SELECT statistics_kind, period_start, period_end, dimension, scope, category_name, is_total,
               accident_count, fatality_count, source_url, collected_at
        FROM public.moel_fatal_accident_statistics
        ORDER BY period_end, statistics_kind, dimension, scope, category_name
        """
    ).fetchall()
    keys = ("statistics_kind", "period_start", "period_end", "dimension", "scope", "category_name", "is_total",
            "accident_count", "fatality_count", "source_url", "collected_at")
    return [dict(zip(keys, row)) for row in rows]


def _quarter(period_end):
    return (period_end.month - 1) // 3 + 1


def _key(row):
    return row["dimension"], row["scope"], row["category_name"]


def _series(rows):
    """{(차원, 범위, 항목): {"cumulative": {(연도, 분기): (사고, 사망)}, "final": {연도: (사고, 사망)}}}"""

    series = defaultdict(lambda: {"cumulative": {}, "final": {}})

    for row in rows:
        start, end = row["period_start"], row["period_end"]

        # 연초부터의 누적만 씁니다(다른 시작일의 기간이 섞여 들어와도 무시).
        if start.month != 1 or start.day != 1 or end.year != start.year:
            continue

        values = (row["accident_count"] or 0, row["fatality_count"] or 0)

        if row["statistics_kind"] == "final":
            if end.month == 12:
                series[_key(row)]["final"][end.year] = values
        else:
            series[_key(row)]["cumulative"][end.year, _quarter(end)] = values

    return series


def _quarterly(cumulative):
    """잠정 누적을 분기 값으로 바꿉니다. 앞 분기 누적이 없으면 그 분기는 계산하지 않습니다."""

    points = []

    for (year, quarter), (accidents, fatalities) in sorted(cumulative.items()):
        if quarter == 1:
            points.append({"year": year, "quarter": quarter, "accidents": accidents, "fatalities": fatalities})
            continue

        previous = cumulative.get((year, quarter - 1))

        if previous is None:
            continue

        point = {"year": year, "quarter": quarter, "accidents": accidents - previous[0],
                 "fatalities": fatalities - previous[1]}

        # 앞 분기 누적이 나중에 고쳐져 빼면 음수가 되는 경우입니다(소수 유형에서 1명 단위로 생김).
        if point["accidents"] < 0 or point["fatalities"] < 0:
            point.update(accidents=max(point["accidents"], 0), fatalities=max(point["fatalities"], 0), adjusted=True)

        points.append(point)

    return points


def _annual(entry):
    """연간 값입니다. 확정치가 있으면 확정치, 없으면 잠정 연간 누적입니다."""

    years = {year for year, quarter in entry["cumulative"] if quarter == 4} | set(entry["final"])
    annual = []

    for year in sorted(years):
        if year in entry["final"]:
            accidents, fatalities = entry["final"][year]
            kind = "final"
        else:
            accidents, fatalities = entry["cumulative"][year, 4]
            kind = "provisional"

        annual.append({"year": year, "accidents": accidents, "fatalities": fatalities, "kind": kind})

    return annual


def _rate(current, previous):
    """전년 같은 기간 대비 증감률(%)입니다. 비교 기준이 작으면 None입니다."""

    if previous < MIN_RATE_BASE:
        return None

    return round((current - previous) / previous * 100, 1)


def _year_to_date(entry, year, quarter):
    current = entry["cumulative"].get((year, quarter))
    previous = entry["cumulative"].get((year - 1, quarter))

    if current is None or previous is None:
        return None

    return {"current": current[1], "previous": previous[1], "change": current[1] - previous[1],
            "rate": _rate(current[1], previous[1]),
            "accidents": {"current": current[0], "previous": previous[0], "change": current[0] - previous[0]}}


def _this_year_forecast(entry, year, quarter):
    """올해 최신 누적 × 지난해들의 (잠정 연간 ÷ 같은 분기 누적) 비율 범위입니다. 4분기까지 나왔으면 전망하지 않습니다."""

    if quarter == 4:
        return None

    current = entry["cumulative"].get((year, quarter))

    if current is None or current[1] < MIN_FORECAST_COUNT:
        return None

    ratios = []

    for past in sorted({past for past, _ in entry["cumulative"] if past < year}):
        partial = entry["cumulative"].get((past, quarter))
        full = entry["cumulative"].get((past, 4))

        if partial and full and partial[1] > 0:
            ratios.append(full[1] / partial[1])

    if len(ratios) < 2:
        return None

    # 이미 발생한 사망자 수보다 낮게 전망하지 않습니다(지난해 누적이 고쳐져 비율이 1보다 작아진 경우).
    ratios = [max(ratio, 1.0) for ratio in ratios]
    return {"low": round(current[1] * min(ratios)), "mid": round(current[1] * mean(ratios)),
            "high": round(current[1] * max(ratios)), "basis_years": len(ratios), "year_to_date": current[1]}


def _next_year_forecast(annual, this_year):
    """완결된 해들의 전년 대비 비율 범위를 올해 전망 가운데값에 곱합니다."""

    if this_year is None:
        return None

    values = [item["fatalities"] for item in annual]
    ratios = [after / before for before, after in zip(values, values[1:]) if before > 0]

    if len(ratios) < 2:
        return None

    return {"low": round(this_year["mid"] * min(ratios)), "mid": round(this_year["mid"] * mean(ratios)),
            "high": round(this_year["mid"] * max(ratios)), "basis_years": len(ratios) + 1}


def _seasonality(quarterly):
    """완결된 해(4개 분기가 다 있는 해)에서 분기별 사망자 비중(%)의 평균입니다. 2개 해 미만이면 None입니다."""

    by_year = defaultdict(dict)

    for point in quarterly:
        by_year[point["year"]][point["quarter"]] = point["fatalities"]

    shares = [[values[quarter] / sum(values.values()) for quarter in (1, 2, 3, 4)]
              for values in by_year.values() if len(values) == 4 and sum(values.values()) >= MIN_FORECAST_COUNT]

    if len(shares) < 2:
        return None

    average = [round(mean(year[index] for year in shares) * 100, 1) for index in range(4)]
    return {"shares": average, "peak_quarter": average.index(max(average)) + 1, "basis_years": len(shares)}


def _severity(annual):
    """연간 값을 모두 더한 사고 1건당 사망자 수입니다(확정·잠정 연간 그대로). 사고가 없으면 None입니다."""

    accidents = sum(value["accidents"] for value in annual)
    fatalities = sum(value["fatalities"] for value in annual)

    if not accidents:
        return None

    return {"accidents": accidents, "fatalities": fatalities, "per_accident": round(fatalities / accidents, 2),
            "years": [annual[0]["year"], annual[-1]["year"]]}


def _pearson(xs, ys):
    mx, my = mean(xs), mean(ys)
    sx = sum((x - mx) ** 2 for x in xs) ** 0.5
    sy = sum((y - my) ** 2 for y in ys) ** 0.5

    if sx == 0 or sy == 0:
        return None

    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def _correlations(type_series):
    """사고 유형끼리 분기 사망자 수가 함께 움직인 쌍입니다. 산포도용 점(분기별 두 값)을 같이 돌려줍니다."""

    eligible = {name: {(point["year"], point["quarter"]): point["fatalities"] for point in points}
                for name, points in type_series.items()
                if sum(point["fatalities"] for point in points) >= MIN_CORRELATION_TOTAL}
    names = sorted(eligible)
    pairs = []

    for index, first in enumerate(names):
        for second in names[index + 1:]:
            quarters = sorted(set(eligible[first]) & set(eligible[second]))

            if len(quarters) < MIN_CORRELATION_POINTS:
                continue

            xs = [eligible[first][quarter] for quarter in quarters]
            ys = [eligible[second][quarter] for quarter in quarters]
            r = _pearson(xs, ys)

            if r is None or abs(r) < CORRELATION_THRESHOLD:
                continue

            pairs.append({"a": first, "b": second, "r": round(r, 2), "n": len(quarters),
                          "points": [{"year": year, "quarter": quarter, "a": x, "b": y}
                                     for (year, quarter), x, y in zip(quarters, xs, ys)]})

    return sorted(pairs, key=lambda pair: -abs(pair["r"]))


def _ranking(items):
    """올해 누적 증감 폭 순위입니다. 증가는 큰 순, 감소는 작은 순으로 상위 TOP_N개입니다."""

    measured = [item for item in items if item["year_to_date"]]
    rising = sorted((item for item in measured if item["year_to_date"]["change"] > 0),
                    key=lambda item: (-item["year_to_date"]["change"], item["name"]))
    falling = sorted((item for item in measured if item["year_to_date"]["change"] < 0),
                     key=lambda item: (item["year_to_date"]["change"], item["name"]))
    def summary(item):
        return {"name": item["name"], **{key: item["year_to_date"][key] for key in ("current", "previous", "change", "rate")}}

    return {"rising": [summary(item) for item in rising[:TOP_N]], "falling": [summary(item) for item in falling[:TOP_N]]}


def _fingerprint(rows):
    """통계 값이 바뀌었는지 보는 지문입니다. 수집 시각이 아니라 값으로 만들어 재수집만으로는 바뀌지 않습니다."""

    content = sorted((row["statistics_kind"], str(row["period_start"]), str(row["period_end"]), row["dimension"],
                      row["scope"], row["category_name"], row["accident_count"], row["fatality_count"]) for row in rows)
    return hashlib.sha256(json.dumps(content, ensure_ascii=False).encode("utf-8")).hexdigest()


def build_statistics(rows):
    """통계 행으로 그래프·해석에 쓸 분석 결과를 만듭니다.

    입력: load_rows 결과(dict 목록)
    출력: {"basis", "overall", "accident_types"{범위: [...]}, "industries", "regions", "rankings", "correlations"}
          각 항목은 name, quarterly(분기 값), annual(연간 값), seasonality(분기 비중), severity(사고당 사망자),
          year_to_date(올해 누적 증감), forecast(올해·내년 전망)를 가집니다.
    """

    provisional = [row for row in rows if row["statistics_kind"] == "provisional"]

    if not provisional:
        raise ValueError("잠정 통계가 없어 분석할 수 없습니다.")

    latest_end = max(row["period_end"] for row in provisional)
    year, quarter = latest_end.year, _quarter(latest_end)
    series = _series(rows)
    totals = {_key(row) for row in rows if row["is_total"]}

    def item(key):
        entry = series[key]
        annual = _annual(entry)
        this_year = _this_year_forecast(entry, year, quarter)
        quarterly = _quarterly(entry["cumulative"])
        return {"name": key[2], "quarterly": quarterly, "annual": annual, "seasonality": _seasonality(quarterly),
                "severity": _severity(annual),
                "year_to_date": _year_to_date(entry, year, quarter),
                "forecast": {"this_year": this_year, "next_year": _next_year_forecast(
                    [value for value in annual if value["year"] < year], this_year)}}

    def items(dimension, scope):
        return [item(key) for key in sorted(series) if key[:2] == (dimension, scope) and key not in totals]

    total_key = next((key for key in series if key[:2] == ("accident_type", "all") and key in totals), None)

    if total_key is None:
        raise ValueError("사고 유형 전체 합계 행이 없어 분석할 수 없습니다.")

    accident_types = {scope: items("accident_type", scope) for scope in SCOPES}
    industries = items("industry", "economic_activity")
    regions = [entry for entry in items("region", "province") if entry["name"] != "분류불능"]

    return {
        "basis": {
            "source": SOURCE_LABEL,
            "year": year, "quarter": quarter,
            "period": {"start": date(year, 1, 1).isoformat(), "end": latest_end.isoformat()},
            "kind": "provisional",
            "final_years": sorted({row["period_end"].year for row in rows if row["statistics_kind"] == "final"}),
            "collected_at": max(row["collected_at"] for row in rows).isoformat(),
            "source_urls": sorted({row["source_url"] for row in rows if row["source_url"]}),
            "fingerprint": _fingerprint(rows),
        },
        "overall": item(total_key),
        "accident_types": accident_types,
        "industries": industries,
        "regions": regions,
        "rankings": {"accident_types": _ranking(accident_types["all"]), "industries": _ranking(industries),
                     "regions": _ranking(regions)},
        "correlations": _correlations({entry["name"]: entry["quarterly"] for entry in accident_types["all"]}),
    }


QUARTER_MONTHS = {1: "1~3월", 2: "4~6월", 3: "7~9월", 4: "10~12월"}


UNKNOWN_INDUSTRIES = ("미상", "분류불능", "불명", "확인")


def industry_scope(industry):
    """사이렌 업종 글자를 통계 업종 범위로 바꿉니다(건설업·제조업·그 밖). 업종이 없거나 미상이면 None입니다."""

    industry = (industry or "").strip()

    if not industry or any(word in industry for word in UNKNOWN_INDUSTRIES):
        return None

    return "construction" if "건설" in industry else "manufacturing" if "제조" in industry else "other"


def _ranked(items):
    measured = [entry for entry in items if entry["year_to_date"]]
    return sorted(measured, key=lambda entry: (-entry["year_to_date"]["current"], entry["name"]))


def type_section(statistics, official_type, industry=None, as_of=None):
    """보고서의 '통계로 본 이 유형' 칸입니다. 모델 없이 코드가 이 사고에 맞는 세 가지를 문장으로 만듭니다.

    1) 무게: 이 유형이 올해 사고사망에서 차지하는 비중과 순위(무엇부터 챙길지). 사고 1건당 사망자가 전체 평균의
       1.2배 이상인 유형(화재·폭발, 산소결핍 등)은 '한 번 나면 큰 유형'으로 표시하고 그 배수를 문장으로 씁니다(severe).
    2) 내 업종: 이번 사고 업종(건설·제조·그 밖)에서 이 유형의 올해 증감. 업종을 모르면 쓰지 않습니다.
    3) 남은 기간: 예년 분기 비율로 본 올해 남은 기간 추가 사망 범위와, 지금 분기가 예년에 차지한 비중

    입력: build_statistics 결과, official_type(공식 유형), industry(사고 업종 글자), as_of(발행일)
    출력: {"name", "scope", "scope_label", "lines": [문장], "chart": {"all": 분기값, "scope": 분기값}} 또는 None
    """

    if not statistics or not official_type:
        return None

    entries = statistics["accident_types"]["all"]
    item = next((entry for entry in entries if entry["name"] == official_type), None)

    if item is None or not item["year_to_date"]:
        return None

    basis = statistics["basis"]
    period = f"{basis['year']}년 1~{basis['quarter'] * 3}월"
    current = item["year_to_date"]["current"]
    overall = statistics["overall"]["year_to_date"]
    total = overall["current"] if overall else 0
    if total:
        ranked = _ranked(entries)
        rank = next(index for index, entry in enumerate(ranked, 1) if entry["name"] == official_type)
        order = "가장 많습니다" if rank == 1 else f"{rank}번째로 많습니다"
        lines = [f"{official_type} 사고사망은 {period} {current}명으로 전체 {total}명의 {round(current / total * 100)}%이며, "
                 f"사고 유형 중 {order}."]
    else:
        lines = [f"{official_type} 사고사망은 {period} {current}명입니다."]

    severity, average = item["severity"], statistics["overall"]["severity"]
    severe = bool(severity and average and severity["accidents"] >= MIN_SEVERITY_ACCIDENTS
                  and severity["per_accident"] >= average["per_accident"] * SEVERE_RATIO)

    if severe:
        ratio = round(severity["per_accident"] / average["per_accident"], 1)
        lines.append(f"{official_type}은 {severity['years'][0]}~{severity['years'][1]}년 사고 {severity['accidents']}건에 "
                     f"{severity['fatalities']}명이 사망해 사고 1건당 {severity['per_accident']}명으로, "
                     f"전체 평균({average['per_accident']}명)의 {ratio}배입니다. 한 번 발생하면 여러 명이 함께 사망하는 경우가 많습니다.")

    scope = industry_scope(industry)
    scope_label = None if scope is None else SCOPES[scope] if scope != "other" else "건설·제조 외 업종"
    scoped = None if scope is None else next(
        (entry for entry in statistics["accident_types"][scope] if entry["name"] == official_type), None)

    if scoped and scoped["year_to_date"]:
        change = scoped["year_to_date"]
        direction = "늘었습니다" if change["change"] > 0 else "줄었습니다" if change["change"] < 0 else "같습니다"
        amount = f"{abs(change['change'])}명" + (f"({change['rate']:+}%)" if change["rate"] is not None else "")
        lines.append(f"{scope_label}의 {official_type} 사고사망은 {change['current']}명으로 전년 같은 기간 "
                     f"{change['previous']}명보다 " + (f"{amount} {direction}." if change["change"] else "같습니다."))

    this_year = item["forecast"]["this_year"]
    seasonality = item["seasonality"]
    # 발행일이 통계 기준 연도를 지났으면(통계가 늦게 나오는 1~2월) '올해 남은 기간'과 '지금'을 말하지 않습니다.
    same_year = as_of is None or as_of.year == basis["year"]
    now_quarter = _quarter(as_of) if as_of and same_year else None

    if this_year and basis["quarter"] < 4 and same_year:
        low, high = this_year["low"] - current, this_year["high"] - current
        rest = f"{QUARTER_MONTHS[basis['quarter'] + 1].split('~')[0]}~12월"
        sentence = f"예년 분기 비율로 보면 올해 남은 {rest}에 {official_type} 사고사망자가 {low}~{high}명 더 나올 수 있습니다."

        if seasonality and now_quarter:
            share = seasonality["shares"][now_quarter - 1]
            sentence += f" 지금({QUARTER_MONTHS[now_quarter]})은 예년 연간 사망의 {share}%가 발생한 시기입니다."

        lines.append(sentence)
    elif seasonality and now_quarter:
        lines.append(f"지금({QUARTER_MONTHS[now_quarter]})은 예년 {official_type} 연간 사망의 "
                     f"{seasonality['shares'][now_quarter - 1]}%가 발생한 시기입니다.")

    # 통계 해석이 이번 사고와 이을 뜻(늘어나는 흐름, 이 유형 사망 중 이 업종의 몫)을 코드가 고를 때 씁니다.
    change = scoped["year_to_date"] if scoped and scoped["year_to_date"] else None
    scope_share = round(change["current"] / current * 100) if change and current else None

    return {"name": official_type, "scope": scope, "scope_label": scope_label, "source": basis["source"],
            "severe": severe, "severity": severity, "average": average, "type_total": current,
            "change": change, "scope_share": scope_share,
            "basis": {"year": basis["year"], "quarter": basis["quarter"], "kind": basis["kind"]},
            "lines": lines,
            "chart": {"all": item["quarterly"], "scope": scoped["quarterly"] if scoped else [],
                      "seasonality": seasonality, "forecast": item["forecast"]}}
