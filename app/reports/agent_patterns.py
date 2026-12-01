"""에이전트 브리핑 사고 보고서의 데이터 패턴을 계산합니다(모델 없음, 숫자는 모두 코드가 셉니다).

사고 한 건을 두 가지 자료에 비춰 봅니다.

1. 공개 사이렌 사고(최근 1년, 같은 재해유형): 몇 건이었는지, 같은 작업·설비(비계·지붕·지게차 등) 사고가 몇 건인지,
   어느 업종·시간대·달에 몰렸는지, 이번 사고가 그 패턴 안에 있는지 밖에 있는지.
   사이렌은 공개된 사고 알림이라 전체 사고 수가 아니므로 결과에 '공개 사이렌 사고 기준'을 붙입니다.
2. 고용노동부 재해조사보고서(같은 재해유형): 원인 항목(❍ 제목)에서 반복된 요인(작업계획서·안전대 부착설비 등)이
   몇 건에서 나왔는지, 예방대책에서 반복된 조치가 무엇인지, 같은 작업·설비의 대표 사례(재해발생 과정·원인·대책 원문).

결과는 보고서 작성 모델이 인용할 근거(Evidence)로도 만듭니다. 모델은 이 숫자를 해석만 하고 새 숫자를 만들지 않습니다.
"""
import re
from collections import Counter
from datetime import timedelta

from app.agents.evidence import Evidence
from app.reports.agent_cases import OFFICIAL_TYPES

WINDOW_DAYS = 365
MAX_REPRESENTATIVE_CASES = 3
# 판정 기준(코드가 정하고 모델은 따름): 같은 작업 사고 5건 이상이면 반복, 비교 대상이 10건 이상일 때 이번 사고의
# 업종·시간대가 그중 10% 미만이면 드묾, 같은 유형 재해조사보고서 5건 이상이어야 반복 원인으로 봅니다.
MIN_REPEAT = 5
RARE_SHARE = 10
# 비교 대상이 이보다 적으면 업종·시간대가 드문지 판정하지 않습니다(3건 중 0건을 '드묾'으로 보지 않음).
MIN_COMPARISON = 10
# 근무 시간대는 표본이 적어 드물어 보여도 의미가 없어 '드문 시간대'로 판정하지 않습니다(새벽·이른 아침·저녁 이후만).
WORKING_BANDS = {"9~12시", "12~15시", "15~18시"}
MIN_CASES_FOR_FACTORS = 5
SAME_WORK_EXAMPLES = 4
ACCIDENT_MECHANISMS = {
    "skylight_fall": re.compile(r"채광창[^.]{0,35}(?:밟|파손|깨)[^.]{0,30}(?:추락|떨어)"),
    "released_load_strike": re.compile(r"(?:이탈|빠져|떨어져)[^.]{0,35}굴러[^.]{0,50}(?:부딪|맞아|깔려)"),
}
# 원인·대책 항목의 글머리: '❍', 'm '(❍가 깨진 글자), 'ㅇ ', 'o ', '1)' 처럼 줄 첫머리에 옵니다.
BULLET = re.compile(r"^\s*(?:❍|[mㅇo]\s|\d{1,2}\)\s*)\s*")

# 사고 설명에서 찾을 작업·설비 단어(앞에 있을수록 구체적이라 먼저 고릅니다).
WORK_KEYWORDS = (
    "고소작업대", "이동식비계", "비계", "사다리", "채광창", "슬레이트", "지붕", "옥상", "개구부", "작업발판", "철골", "거푸집",
    "외벽", "단부", "엘리베이터", "피트", "선박", "블록",
    "달비계", "곤돌라", "승강기", "리프트", "맨홀", "트럭", "덤프", "지게차", "굴착기", "크레인", "인양", "타워크레인",
    "컨베이어", "롤러", "프레스", "혼합기", "배합기", "파쇄기", "절단기", "벨트", "회전체", "탱크", "저장조", "집수정",
    "밀폐공간", "배관", "용접", "절단", "도장", "벌목", "토사", "굴착", "옹벽", "석축", "중량물", "코일", "전선", "분전반",
)

# 재해조사 원인·대책 항목을 묶을 반복 요인과 그 단어들입니다.
FACTORS = {
    "작업계획서·작업지휘자": ("작업계획", "작업지휘자"),
    "위험성평가": ("위험성 평가", "위험성평가"),
    "개인보호구(안전모·안전대 착용)": ("보호구", "안전모", "안전대 착용", "안전띠"),
    "안전대 부착설비": ("안전대 부착설비", "부착설비"),
    "작업발판·안전난간": ("작업발판", "안전난간", "난간"),
    "추락방호망·추락방지 조치": ("추락방호망", "방호망", "추락방지", "추락 방지", "지붕 위에서의 위험방지"),
    "개구부 덮개": ("개구부", "덮개"),
    "관리감독·작업감시": ("관리감독", "감시", "관리감독자"),
    "방호장치·운전정지": ("방호장치", "운전정지", "운전 정지", "작동 중", "회전축", "인터록", "잠금"),
    "중량물·인양 취급": ("중량물", "인양", "훅", "줄걸이", "슬링"),
    "차량·건설기계 운행": ("차량계", "지게차", "굴착기", "유도자", "신호수", "전도의 방지"),
    "출입통제·작업공간": ("출입금지", "출입 금지", "통로", "안전거리", "작업공간"),
    "가스·산소 측정과 환기": ("산소", "농도", "환기", "측정", "질식", "중독"),
    "화재·폭발 예방": ("인화성", "정전기", "화기", "폭발"),
    "교육·자격": ("교육", "자격"),
}
TIME_BANDS = ((0, 6, "0~6시"), (6, 9, "6~9시"), (9, 12, "9~12시"), (12, 15, "12~15시"), (15, 18, "15~18시"),
              (18, 24, "18~24시"))


def work_keyword(*texts):
    """사고 설명·제목에서 가장 구체적인 작업·설비 단어 하나를 고릅니다. 없으면 None입니다."""

    joined = " ".join(text or "" for text in texts)
    found = [keyword for keyword in WORK_KEYWORDS if keyword in joined]
    # '달비계'가 있으면 그 안의 '비계'가 아니라 '달비계'를 고릅니다(더 긴 단어에 포함된 짧은 단어는 뺌).
    specific = [keyword for keyword in found if not any(keyword != other and keyword in other for other in found)]
    return specific[0] if specific else None


def time_band(value):
    if value is None:
        return None

    return next(label for start, end, label in TIME_BANDS if start <= value.hour < end)


def points(text):
    """'❍ 제목 - 설명' 형식의 원인·대책 항목을 [{"title", "detail"}]로 나눕니다(글머리 'm', 'ㅇ', '1)'도 받음)."""

    found = []

    for line in (text or "").splitlines():
        bullet = BULLET.match(line)

        if bullet and line[bullet.end():].strip():
            found.append({"title": line[bullet.end():].strip(), "lines": []})
        elif found and line.strip():
            found[-1]["lines"].append(line.strip().lstrip("-").strip())

    return [{"title": item["title"], "detail": " ".join(item["lines"])} for item in found]


def factors(items):
    """원인·대책 항목에서 반복 요인을 고릅니다. 한 사례 안에서 같은 요인은 한 번만 셉니다."""

    text = " ".join(f"{item['title']} {item['detail']}" for item in items)
    return {name for name, words in FACTORS.items() if any(word in text for word in words)}


def _share(count, total):
    return round(count / total * 100) if total else 0


def accident_mechanism(text):
    return next((name for name, pattern in ACCIDENT_MECHANISMS.items() if pattern.search(text)), None)


def siren_pattern(sirens, case, as_of):
    """최근 1년 같은 유형 공개 사이렌 사고에서 이번 사고의 위치를 계산합니다.

    입력: sirens(같은 유형 사이렌 [{"siren_id","accident_date","accident_time","industry","description","title"}]),
          case(이번 사고), as_of(기준일)
    """

    start = as_of - timedelta(days=WINDOW_DAYS)
    recent = [item for item in sirens if item["accident_date"] and start <= item["accident_date"] < as_of]
    keyword = work_keyword(case.get("description"), case.get("title"))
    same_work = [item for item in recent if keyword and keyword in (item.get("description") or "")]
    mechanism = accident_mechanism(case.get("description") or "")
    matching_mechanism = sum(accident_mechanism(item.get("description") or "") == mechanism
                             for item in same_work) if mechanism else None
    base = same_work if len(same_work) >= MIN_REPEAT else recent
    industries = Counter(item.get("industry") or "미상" for item in base)
    bands = Counter(band for band in (time_band(item.get("accident_time")) for item in base) if band)
    known_times = sum(bands.values())
    months = Counter(item["accident_date"].strftime("%Y-%m") for item in base)
    industry, band = case.get("industry") or "미상", time_band(case.get("accident_time"))
    month = case["accident_date"].strftime("%Y-%m") if case.get("accident_date") else None
    return {
        "period": {"start": start.isoformat(), "end": (as_of - timedelta(days=1)).isoformat()},
        "accident_type": case.get("accident_type"), "total": len(recent),
        "work_keyword": keyword, "same_work": len(same_work), "basis": "same_work" if base is same_work else "type",
        "matching_mechanism": matching_mechanism,
        # 같은 작업 사고가 실제로 어떤 경위였는지(최근 순 몇 건). 건수에 의미를 붙일 재료입니다.
        "same_work_examples": [_clip(item.get("description"), 90) for item in
                               sorted(same_work, key=lambda item: item["accident_date"], reverse=True)[:SAME_WORK_EXAMPLES]],
        "industries": industries.most_common(5), "time_bands": bands.most_common(), "months": sorted(months.items()),
        "this_case": {"industry": industry, "industry_count": industries.get(industry, 0), "time_band": band,
                      "time_band_count": bands.get(band, 0) if band else 0, "month": month,
                      "month_count": months.get(month, 0) if month else 0},
        "judgments": {
            "repeated": len(same_work) >= MIN_REPEAT,
            "rare_industry": bool(case.get("industry")) and len(base) >= MIN_COMPARISON
                             and _share(industries.get(industry, 0), len(base)) < RARE_SHARE,
            "rare_time_band": bool(band) and band not in WORKING_BANDS and known_times >= MIN_COMPARISON
                              and _share(bands.get(band, 0), known_times) < RARE_SHARE,
        },
    }


def case_pattern(cases, keyword=None):
    """같은 유형 재해조사보고서의 반복 원인·대책과 대표 사례입니다.

    입력: cases([{"content_id","accident_date","industry_name","business_size_text","accident_summary","causes",
                  "prevention_measures","source_url","process"(재해발생 과정 원문, 선택)}]), keyword(작업·설비 단어)
    """

    parsed = []

    for case in cases:
        causes, measures = points(case.get("causes")), points(str(case.get("prevention_measures") or ""))
        text = " ".join(str(case.get(key) or "") for key in ("accident_summary", "causes", "process"))
        parsed.append({**case, "cause_points": causes, "measure_points": measures, "cause_factors": sorted(factors(causes)),
                       "measure_factors": sorted(factors(measures)), "same_work": bool(keyword and keyword in text)})

    # 반복 원인은 같은 작업 사례가 충분할 때 그 사례들로만 셉니다. 유형 전체로 세면 같은 유형 사고마다
    # 똑같은 요인('개인보호구 28건')이 나와 이 사고에 대해 새로 알려 주는 것이 없습니다.
    same = [case for case in parsed if case["same_work"]]
    enough = len(same) >= MIN_CASES_FOR_FACTORS
    counted = same if enough else parsed
    cause_counts, prevention_counts = Counter(), Counter()

    for case in counted:
        cause_counts.update(case["cause_factors"])
        prevention_counts.update(case["measure_factors"])

    # 같은 작업·설비 사례 → 원인 요인이 많이 겹치는 사례 → 최근 사례 순으로 대표 사례를 고릅니다.
    top = {name for name, _ in cause_counts.most_common(3)}
    representative = sorted(parsed, key=lambda case: (not case["same_work"], -len(top & set(case["cause_factors"])),
                                                       -(case["accident_date"].toordinal() if case.get("accident_date") else 0),
                                                       case["content_id"]))[:MAX_REPRESENTATIVE_CASES]
    return {"total": len(cases), "work_keyword": keyword, "same_work": len(same),
            "factor_basis": "same_work" if enough else "type", "enough_for_factors": enough,
            "cause_factors": cause_counts.most_common(), "prevention_factors": prevention_counts.most_common(),
            "representative": representative}


def weak_pattern(patterns):
    """같은 작업 반복도, 업종·시간대의 드묾도, 재해조사 반복 원인도 없으면 패턴이 약한 사고입니다."""

    if not patterns:
        return True

    # 같은 장비를 썼더라도 확인된 사고 경위가 겹치지 않으면 배경 통계를 헤드라인에 쓰지 않습니다.
    if patterns["sirens"].get("matching_mechanism") == 0:
        return True

    judgments = patterns["sirens"]["judgments"]
    return not (any(judgments.values()) or patterns["cases"]["enough_for_factors"])


# 공식 통계 유형이 같지 않아도 사고 경위가 겹치는 유형입니다(질식·중독은 중독·질식 보고서와 함께 봅니다).
RELATED_TYPES = {"질식": ("중독·질식",), "중독": ("중독·질식",), "중독·질식": ("질식", "중독")}


def related_types(accident_type):
    """같이 볼 재해유형 이름들입니다. 공식 통계 유형이 같은 사이렌 유형(화재·폭발·파열 등)과 RELATED_TYPES를 더합니다."""

    if not accident_type:
        return []

    official = OFFICIAL_TYPES.get(accident_type)
    same = [name for name, target in OFFICIAL_TYPES.items() if official and target == official]
    return list(dict.fromkeys([accident_type, *same, *RELATED_TYPES.get(accident_type, ())]))


def load_type_sirens(connection, accident_type, as_of):
    rows = connection.execute(
        """
        SELECT s.id, s.title, s.accident_date, s.accident_time, s.industry, s.description
        FROM public.sirens s JOIN public.accident_types t ON t.id = s.accident_type_id
        WHERE t.name = ANY(%s) AND s.accident_date >= %s::date - %s AND s.accident_date < %s
        """,
        (related_types(accident_type), as_of, WINDOW_DAYS, as_of),
    ).fetchall()
    keys = ("siren_id", "title", "accident_date", "accident_time", "industry", "description")
    return [dict(zip(keys, row)) for row in rows]


def load_type_cases(connection, accident_type):
    """같은 재해유형 재해조사보고서와, 원문 중 '재해발생 과정·경위' 조각을 읽습니다."""

    rows = connection.execute(
        """
        SELECT a.content_id, a.accident_date, a.industry_name, a.business_size_text, a.accident_summary, a.causes,
               a.prevention_measures, d.source_url,
               (SELECT string_agg(ch.chunk_text, E'\n' ORDER BY ch.chunk_index)
                FROM public.document_chunks ch
                WHERE ch.content_id = a.content_id AND ch.is_current
                  AND ch.chunk_text ~ '재해\\s*발생\\s*과정') AS process
        FROM public.accident_cases a
        JOIN public.accident_types t ON t.id = a.accident_type_id
        LEFT JOIN LATERAL (
            SELECT sd.source_url FROM public.content_document cd
            JOIN public.source_document sd ON sd.document_id = cd.document_id
            WHERE cd.content_id = a.content_id ORDER BY sd.document_id LIMIT 1
        ) d ON true
        WHERE t.name = ANY(%s)
        ORDER BY a.accident_date DESC NULLS LAST, a.content_id
        """,
        (related_types(accident_type),),
    ).fetchall()
    keys = ("content_id", "accident_date", "industry_name", "business_size_text", "accident_summary", "causes",
            "prevention_measures", "source_url", "process")
    return [dict(zip(keys, row)) for row in rows]


def build_patterns(connection, case, as_of):
    """사고 한 건의 사이렌 패턴과 재해조사 패턴을 계산합니다."""

    kind = case.get("accident_type")
    sirens = [item for item in load_type_sirens(connection, kind, as_of) if str(item["siren_id"]) != str(case["siren_id"])]
    keyword = work_keyword(case.get("description"), case.get("title"))
    return {"sirens": siren_pattern(sirens, case, as_of), "cases": case_pattern(load_type_cases(connection, kind), keyword)}


def _process(text):
    """원문 조각에서 '재해발생 과정' 제목 뒤의 시간순 경위만 남깁니다(앞의 사고 개요 반복을 뺌)."""

    match = re.search(r"재해\s*발생\s*과정", text or "")
    return text[match.end():] if match else text


def _clip(text, limit):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _judgment_line(sirens):
    """코드가 내린 판정을 근거에 적어, 모델이 문턱값을 다시 판단하지 않게 합니다."""

    judgments, this = sirens["judgments"], sirens["this_case"]
    work = sirens["work_keyword"]
    repeated = (f"'{work}' 관련 사고가 반복됨" if judgments["repeated"]
                else (f"'{work}' 관련 사고는 적어 반복으로 보지 않음" if work else "같은 작업 기준 판정 없음"))
    industry = f"이번 업종({this['industry']})은 이 패턴에서 {'드묾' if judgments['rare_industry'] else '흔함'}"
    band = (f"이번 시간대({this['time_band']})는 {'드묾' if judgments['rare_time_band'] else '흔함'}"
            if this["time_band"] else "시간대 판정 없음")
    return f"판정: {repeated}, {industry}, {band}"


def pattern_evidence(patterns):
    """패턴을 보고서 작성 모델이 인용할 근거로 만듭니다(pattern:sirens, pattern:cases, case:<id>)."""

    found = []
    sirens, cases = patterns["sirens"], patterns["cases"]

    if sirens["total"]:
        subject = (f"그중 '{sirens['work_keyword']}' 관련 {sirens['same_work']}건"
                   if sirens["work_keyword"] else "작업·설비 단어를 특정하지 못함")
        scope = f"'{sirens['work_keyword']}' 관련 사고" if sirens["basis"] == "same_work" else "같은 유형 전체"
        this = sirens["this_case"]
        lines = [
            f"{sirens['period']['start']}~{sirens['period']['end']} 공개 사이렌 {sirens['accident_type']} 사고 {sirens['total']}건, {subject}",
            f"{scope} 업종: " + ", ".join(f"{name} {count}건" for name, count in sirens["industries"]),
            f"{scope} 시간대: " + ", ".join(f"{name} {count}건" for name, count in sirens["time_bands"]),
            f"{scope} 월별: " + ", ".join(f"{month} {count}건" for month, count in sirens["months"]),
            f"이번 사고: 업종 {this['industry']}(같은 업종 {this['industry_count']}건), "
            f"시간대 {this['time_band'] or '미상'}(같은 시간대 {this['time_band_count']}건), "
            f"사고 달 {this['month'] or '미상'}(같은 달 {this['month_count']}건)",
            _judgment_line(sirens),
            *(f"같은 작업 사고 경위: {example}" for example in sirens.get("same_work_examples", [])),
        ]
        found.append(Evidence(evidence_id="pattern:sirens", kind="pattern",
                              title=f"공개 사이렌 사고 패턴 · {sirens['accident_type']} · 최근 1년(공개 사이렌 사고 기준)",
                              text="\n".join(lines), metadata={"basis": sirens["basis"]}))

    if cases["total"]:
        same_work = cases.get("factor_basis") == "same_work"
        basis = (f"'{cases['work_keyword']}' 관련 사례 {cases['same_work']}건 기준" if same_work
                 else f"같은 유형 사례 {cases['total']}건 기준")
        lines = [f"같은 유형 재해조사보고서 {cases['total']}건"
                 + (f", 그중 '{cases['work_keyword']}' 관련 {cases['same_work']}건" if cases["work_keyword"] else ""),
                 "판정: " + (f"'{cases['work_keyword']}' 관련 사례가 충분해 반복 원인으로 볼 수 있음" if cases["enough_for_factors"]
                            else "같은 작업 사례가 적어 반복 원인으로 보지 않음(대표 사례로만 다룸)"),
                 f"원인에 나온 요인({basis}): " + ", ".join(f"{name} {count}건" for name, count in cases["cause_factors"]),
                 f"예방대책에 나온 요인({basis}): " + ", ".join(f"{name} {count}건" for name, count in cases["prevention_factors"])]
        found.append(Evidence(evidence_id="pattern:cases", kind="pattern",
                              title="고용노동부 재해조사보고서 반복 원인·대책", text="\n".join(lines)))

    for case in cases["representative"]:
        day = case["accident_date"]
        label = " ".join(filter(None, [f"{day.year}. {day.month}. {day.day}." if day else "", case.get("industry_name")]))
        text = "\n".join(filter(None, [
            f"사고 개요: {_clip(case.get('accident_summary'), 400)}",
            f"재해발생 과정: {_clip(_process(case.get('process')), 700)}" if case.get("process") else "",
            "원인: " + " / ".join(f"{item['title']}({_clip(item['detail'], 140)})" for item in case["cause_points"]),
            "대책: " + " / ".join(item["title"] for item in case["measure_points"]),
            f"사업장 규모: {case['business_size_text']}" if case.get("business_size_text") else "",
        ]))
        found.append(Evidence(evidence_id=f"case:{case['content_id']}", kind="investigation_case",
                              title=f"재해조사보고서({label})" if label else "재해조사보고서",
                              text=text, source_url=case.get("source_url"),
                              metadata={"accident_date": str(day) if day else None, "same_work": case["same_work"]}))

    return found
