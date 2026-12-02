"""날씨별 주의 사고·대비·관련 사고 소식입니다(모델 없음).

배치가 새벽에 기상청 단기예보로 오늘 도별 날씨를 받아(app/collectors/kma/forecast.py), 예보 값을 forecast 기준과 비교해
도마다 띄울 항목과 안내 문장(message)을 만듭니다(today). 예: 강원 최저기온 -13℃ → cold, "강원은 오늘 최저기온 -13℃로 한파
기준(-12℃ 이하)에 해당합니다. …에 주의하세요." 백엔드는 블록을 읽어 내려주기만 하고, 판단·문구는 이 파일에서 정합니다.
예보 기준은 특보 기준과 같게 두어 낮에 나올 특보 대부분을 새벽 예보로 미리 잡습니다. 백엔드는 특보를 따로 받지 않고
홈·에이전트 화면 날씨 모두 이 블록의 today를 씁니다. warnings(특보 이름)는 참고용으로만 남겨 둡니다.

- 주의할 사고·대비 문구: 날씨마다 코드에 고정한 문장입니다(숫자·판정이 없어 모델을 쓰지 않음).
- 관련 사고: 공개 사이렌 사고 설명에 그 날씨가 원인으로 적힌 사고(예: '적설로 인해 지붕이 무너지며').
  날씨 통계(비 온 날 사고 비율)는 표본이 적어 쓰지 않고, 원문에 날씨 원인이 적힌 사고만 씁니다.
- 관련 소식: 최근 1년 기사 중 제목에 날씨 단어와 사고 단어가 함께 있는 것, 고용노동부 보도자료 중 제목에 날씨 단어가 있는 것.
"""
import re
from datetime import timedelta

from app.collectors.kma.forecast import today_forecast
from app.reports.home.issues import casualties

WEATHER_KIND = "AGENT_WEATHER"
WEATHER_VERSION = 1
NEWS_DAYS = 365
MAX_SIRENS = 5
MAX_NEWS = 3
MAX_PRESS = 2
ACCIDENT_NEWS_FEEDS = ("NAVER_NEWS", "WEB_NEWS")
PRESS_FEEDS = ("MOEL_PRESS",)
ACCIDENT_WORDS = r"사망|숨져|숨진|목숨|사고|부상|중상|중대재해|깔려|떨어져|추락|쓰러져|감전"
# 판결·재판 기사는 지난 사고라 계절 대비 소식으로 쓰지 않습니다.
COURT_WORDS = re.compile(r"선고|징역|벌금|집행유예|재판|기소|송치|항소")

# months: 계절 안내를 띄울 달(특보가 없어도 이 달에는 대비 항목을 보여줄 수 있음). warnings: 기상청 특보 이름.
# forecast: 새벽 단기예보 값으로 이 항목을 띄울 기준입니다(배치가 비교해 결과만 저장). 값의 이름은 기상청 단기예보 항목을 따릅니다:
#   precipitation_mm(일 강수량 합), precipitation_type(비·눈·비/눈), max_temperature_c, min_temperature_c, wind_speed_ms(최대 풍속).
# siren: 사고 설명에서 날씨가 원인으로 적힌 표현, news: 기사·보도자료 제목에서 찾을 날씨 단어.
# advice는 화면에 그대로 나가므로 존댓말(~합니다)로 씁니다.
HAZARDS = (
    {
        "code": "heavy_rain", "name": "호우·장마", "warnings": ["호우주의보", "호우경보"], "months": [6, 7, 8, 9],
        "forecast": {"precipitation_mm": {"gte": 30}},
        "risks": ["빗길·젖은 바닥에서 지게차·차량이 미끄러져 넘어짐", "비탈면·굴착면·옹벽 무너짐",
                  "물에 잠긴 설비·전선 감전", "지붕·방수포 위 빗물 제거 중 떨어짐"],
        "advice": ["비가 그친 뒤 굴착면·비탈면·옹벽의 균열과 물 고임을 확인하고, 이상이 있으면 아래쪽 작업과 통행을 멈춥니다.",
                   "물에 잠겼던 전기설비는 절연 상태를 확인한 뒤 다시 쓰고, 지게차·차량은 젖은 경사로에서 속도를 줄입니다."],
        "siren": r"강우|우천|폭우|호우|빗물|빗길|비가\s*(?:내|오)|장마|침수",
        "news": r"폭우|호우|집중호우|장마|빗길|침수|강우",
    },
    {
        "code": "typhoon", "name": "태풍", "warnings": ["태풍주의보", "태풍경보"], "months": [8, 9], "forecast": None,
        "risks": ["강풍에 비계·가설 구조물·자재가 넘어짐", "크레인·고소작업대 작업 중 흔들림·전도", "호우로 인한 무너짐·침수"],
        "advice": ["태풍 예보가 나오면 크레인 붐을 내리고 고소작업을 멈추며, 비계 벽이음·가설 구조물 고정과 적재 자재 결속을 확인합니다.",
                   "태풍이 지난 뒤 작업을 다시 시작하기 전에 비계·거푸집·굴착면을 점검합니다."],
        "siren": r"태풍",
        "news": r"태풍",
    },
    {
        "code": "wind", "name": "강풍", "warnings": ["강풍주의보", "강풍경보"], "months": [3, 4, 5], "forecast": {"wind_speed_ms": {"gte": 14}},
        "risks": ["바람에 자재·벌도목·구조물이 넘어지거나 날아옴", "크레인 인양물 흔들림", "고소작업대·비계 위 균형 상실"],
        "advice": ["순간풍속이 초당 10m를 넘으면 철골 조립과 타워크레인 설치·해체를, 초당 20m를 넘으면 타워크레인 운전을 멈춥니다.",
                   "세워 둔 판넬·거푸집·자재는 바람에 넘어지지 않게 묶거나 눕혀 둡니다."],
        "siren": r"강풍|돌풍|바람에|바람으로",
        "news": r"강풍|돌풍",
    },
    {
        "code": "heat", "name": "폭염", "warnings": ["폭염주의보", "폭염경보"], "months": [6, 7, 8, 9], "forecast": {"max_temperature_c": {"gte": 33}},
        "risks": ["옥외·고온 작업 중 온열질환(열사병·열탈진)", "혼자 작업하다 쓰러진 뒤 늦게 발견"],
        "advice": ["체감온도 33℃ 이상이면 2시간마다 20분 이상 쉬게 하고, 35℃ 이상이면 무더운 시간대(14~17시) 옥외작업을 줄이거나 멈춥니다.",
                   "그늘진 휴식 장소와 물을 작업 장소 가까이 두고, 혼자 일하는 작업자는 정해진 간격으로 상태를 확인합니다."],
        "siren": r"폭염|열사병|일사병|온열|무더위|더위", "types": ["온열질환"],
        "news": r"폭염|열사병|온열질환|무더위",
    },
    {
        "code": "heavy_snow", "name": "대설", "warnings": ["대설주의보", "대설경보"], "months": [12, 1, 2],
        "forecast": {"precipitation_type": {"in": ["눈", "비/눈"]}},
        "risks": ["쌓인 눈의 무게로 창고·가설건축물 지붕 무너짐", "지붕 위 제설 중 떨어짐", "눈길·빙판 미끄러짐"],
        "advice": ["눈이 쌓이기 전에 창고·가설건축물·비닐하우스 지붕의 하중을 확인하고, 눈이 쌓이면 지붕 아래 출입을 통제합니다.",
                   "지붕 제설은 안전대 부착설비를 갖춘 경우에만 하고, 가능하면 지붕에 오르지 않는 방법을 씁니다."],
        "siren": r"강설|적설|폭설|대설|눈이\s*(?:내|쌓)|제설\s*(?:작업|중|하)|눈길",
        "news": r"폭설|대설|적설|제설\s*(?:작업|중|하)|눈길",
    },
    {
        "code": "cold", "name": "한파", "warnings": ["한파주의보", "한파경보"], "months": [12, 1, 2], "forecast": {"min_temperature_c": {"lte": -12}},
        "risks": ["결빙된 통로·계단 미끄러짐", "콘크리트 보온용 갈탄·난로 사용 공간의 일산화탄소 중독", "언 배관 녹이는 작업 중 화재"],
        "advice": ["갈탄·난로로 보온하는 밀폐 공간에 들어가기 전 일산화탄소 농도를 측정하고 환기합니다.",
                   "아침 작업 전 통로·계단·작업발판의 결빙을 확인하고 모래나 제빙제를 뿌립니다."],
        "siren": r"한파|결빙|빙판|동결|갈탄|동파",
        "news": r"한파|결빙|빙판|갈탄|동파",
    },
    {
        "code": "thaw", "name": "해빙기", "warnings": [], "months": [2, 3], "forecast": None,
        "risks": ["언 땅이 녹으며 굴착면·비탈면·옹벽 무너짐", "지반 침하로 가설 구조물·장비 기울어짐"],
        "advice": ["해빙기에는 굴착면·비탈면·옹벽의 균열과 지반 침하를 작업 전에 확인하고, 이상이 있으면 아래쪽 작업을 멈춥니다.",
                   "겨우내 세워 둔 가설 구조물과 장비 받침의 기울어짐을 점검합니다."],
        "siren": r"해빙|언\s*땅",
        "news": r"해빙기",
    },
    {
        # 단기예보에는 건조 판단 값(실효습도)이 없어 계절로만 띄웁니다.
        "code": "dry_fire", "name": "건조기 화재", "warnings": ["건조주의보", "건조경보"], "months": [11, 12, 1, 2, 3, 4, 5],
        "forecast": None,
        "risks": ["용접·절단 불티가 가연물에 옮겨붙는 화재", "단열재·보온재가 쌓인 작업장의 화재 확산", "작업 후 남은 불씨로 인한 늦은 화재"],
        "advice": ["용접·용단 작업 전 주변 가연물을 치우거나 방화포로 덮고, 가연물이 남아 있으면 화재감시자를 두고 소화기를 가까이 둡니다.",
                   "작업이 끝난 뒤에도 불씨가 남았는지 한동안 확인하고, 단열재·보온재 근처에서는 불꽃 작업을 피합니다."],
        "siren": r"건조한\s*(?:날씨|대기)|대기\s*건조|건조\s*(?:주의보|경보)|산불",
        "news": r"건조\s*(?:주의보|경보)|대기\s*건조|산불",
    },
)


def _clip(text, limit):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def load_weather_sirens(connection, pattern, as_of, types=()):
    """사고 설명에 날씨 원인이 적힌 공개 사이렌 사고입니다(types: 날씨 자체가 재해유형인 경우, 예: 온열질환). 최근 사고부터 고릅니다."""

    rows = connection.execute(
        """
        SELECT s.id::text, t.name, s.region, s.industry, s.accident_date, s.description
        FROM public.sirens s LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
        WHERE (s.description ~ %s OR t.name = ANY(%s)) AND (s.accident_date IS NULL OR s.accident_date < %s)
        ORDER BY s.accident_date DESC NULLS LAST, s.id
        LIMIT %s
        """,
        (pattern, list(types), as_of, MAX_SIRENS),
    ).fetchall()
    found = []

    for siren_id, kind, region, industry, day, description in rows:
        match = re.search(pattern, description or "")
        # 날씨 표현이 앞쪽에 있으면 설명 처음부터, 뒤쪽에 있으면 그 앞 낱말 경계부터 잘라 원인이 보이게 합니다.
        start = 0 if not match or match.start() < 110 else (description.rfind(" ", 0, match.start() - 30) + 1)
        deaths, injuries = casualties(description)
        found.append({"siren_id": siren_id, "accident_type": kind, "region": region, "industry": industry,
                      "accident_date": day.isoformat() if day else None, "deaths": deaths, "injuries": injuries,
                      "weather_phrase": match.group(0) if match else None,
                      "excerpt": _clip(description[start:start + 160], 150) if description else None})

    return found


def load_weather_news(connection, pattern, as_of, feeds, *, accident=True, limit=MAX_NEWS):
    """최근 1년 기사·보도자료 중 제목에 날씨 단어가 있는 것입니다. accident면 제목에 사고 단어도 있어야 합니다."""

    rows = connection.execute(
        """
        SELECT d.document_id, f.code, d.published_date, d.title, d.source_url
        FROM public.source_document d JOIN public.source_feed f USING (feed_id)
        WHERE f.code = ANY(%s) AND d.published_date BETWEEN %s AND %s AND d.title ~ %s
          AND (NOT %s OR d.title ~ %s)
        ORDER BY d.published_date DESC, d.document_id DESC
        LIMIT %s
        """,
        (list(feeds), as_of - timedelta(days=NEWS_DAYS), as_of, pattern, accident, ACCIDENT_WORDS, limit * 4),
    ).fetchall()
    found = []

    for document_id, feed, published, title, url in rows:
        if accident and COURT_WORDS.search(title):
            continue

        found.append({"document_id": document_id, "feed": feed, "published_date": published.isoformat() if published else None,
                      "title": title, "source_url": url})

    return found[:limit]


def forecast_hazards(values, hazards=HAZARDS):
    """예보 값으로 띄울 항목 code 목록입니다.

    입력: {"precipitation_mm", "precipitation_type", "max_temperature_c", "min_temperature_c", "wind_speed_ms"} 중 받은 값
    기준: gte(이상), lte(이하), in(목록 중 하나). 값이 없으면 그 항목은 고르지 않습니다.
    """

    def matches(name, rule):
        value = values.get(name)
        if value is None:
            return False
        return (("gte" not in rule or value >= rule["gte"]) and ("lte" not in rule or value <= rule["lte"])
                and ("in" not in rule or value in rule["in"]))

    return [hazard["code"] for hazard in hazards
            if hazard.get("forecast") and all(matches(name, rule) for name, rule in hazard["forecast"].items())]


# 안내 문장에 쓰는 예보 값 이름과 단위입니다.
VALUE_LABELS = {"precipitation_mm": ("일 강수량", "mm"), "wind_speed_ms": ("최대 풍속", "m/s"),
                "max_temperature_c": ("최고기온", "℃"), "min_temperature_c": ("최저기온", "℃")}
MESSAGE_RISKS = 2


def _topic(word):
    """'은/는'을 받침에 맞게 붙입니다."""

    last = word[-1] if word else ""
    return word + ("은" if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 else "는")


def _number(value):
    return f"{value:g}"


def province_message(province, values, codes, hazards=HAZARDS):
    """오늘 대비가 필요한 도의 안내 한 문장입니다(코드 틀, 모델 없음).

    예: "강원은 오늘 최저기온 -13℃로 한파 기준(-12℃ 이하)에 해당합니다. 결빙된 통로·계단 미끄러짐, …에 주의하세요."
    """

    chosen = [hazard for hazard in hazards if hazard["code"] in codes]
    reasons = []

    for hazard in chosen:
        for name, rule in hazard["forecast"].items():
            if name in VALUE_LABELS:
                label, unit = VALUE_LABELS[name]
                bound = (f"{_number(rule['gte'])}{unit} 이상" if "gte" in rule else f"{_number(rule['lte'])}{unit} 이하")
                reasons.append(f"{label} {_number(values[name])}{unit}로 {hazard['name']} 기준({bound})")
            else:
                reasons.append(f"{values[name]} 예보로 {hazard['name']} 대비 대상")

    # 한 항목이면 주의할 사고 2개, 여러 항목이면 항목마다 첫 번째 사고를 씁니다.
    risks = chosen[0]["risks"][:MESSAGE_RISKS] if len(chosen) == 1 else [hazard["risks"][0] for hazard in chosen]
    return f"{_topic(province)} 오늘 {', '.join(reasons)}에 해당합니다. {', '.join(risks)}에 주의하세요."


# 묶음 문장에서 값이 가장 심한 도를 부르는 말입니다.
EXTREME_LABELS = {"precipitation_mm": "가장 많은 곳", "wind_speed_ms": "가장 강한 곳",
                  "max_temperature_c": "가장 높은 곳", "min_temperature_c": "가장 낮은 곳"}
GROUP_NAMES = 3      # 문장에 이름을 쓰는 도 수(나머지는 '등 N개 시도')
NATIONWIDE = 12      # 이만큼 이상이면 '전국 대부분'


def _province_names(names):
    if len(names) >= NATIONWIDE:
        return f"전국 대부분({len(names)}개 시도)"
    if len(names) <= GROUP_NAMES:
        return "·".join(names)
    return f"{'·'.join(names[:GROUP_NAMES])} 등 {len(names)}개 시도"


def hazard_group(hazard, items):
    """같은 날씨 항목이 걸린 도를 묶은 카드 하나입니다(코드 틀, 모델 없음).

    입력 items: 그 항목이 걸린 today.provinces 원소. 도는 값이 심한 순(이상 기준은 큰 순, 이하 기준은 작은 순)으로 둡니다.
    예: "오늘 강원·충북·경북 등 6개 시도의 최저기온이 -12℃ 이하로 한파 기준에 해당합니다(가장 낮은 곳 강원 -15℃). …에 주의하세요."
    한 도뿐이면 문장은 그 도의 이 항목만 다룬 province_message와 같습니다.
    """

    name, rule = next(iter(hazard["forecast"].items()))
    if "gte" in rule or "lte" in rule:
        items = sorted(items, key=lambda item: item["values"][name], reverse="gte" in rule)

    risks = ", ".join(hazard["risks"][:MESSAGE_RISKS])
    names = [item["province"] for item in items]

    if len(items) == 1:
        message = province_message(names[0], items[0]["values"], [hazard["code"]], hazards=(hazard,))
    elif name in VALUE_LABELS:
        label, unit = VALUE_LABELS[name]
        bound = f"{_number(rule['gte'])}{unit} 이상" if "gte" in rule else f"{_number(rule['lte'])}{unit} 이하"
        top = items[0]
        message = (f"오늘 {_province_names(names)}의 {label}이 {bound}{'으로' if 'gte' in rule else '로'} {hazard['name']} 기준에 해당합니다"
                   f"({EXTREME_LABELS[name]} {top['province']} {_number(top['values'][name])}{unit}). {risks}에 주의하세요.")
    else:
        # 기준 목록이 아니라 묶인 도들의 실제 예보 값을 씁니다(모두 '비/눈'이면 '비/눈', 섞이면 '눈·비/눈').
        kinds = list(dict.fromkeys(str(item["values"][name]) for item in items if item["values"].get(name)))
        message = (f"오늘 {_province_names(names)}에 {'·'.join(kinds) or rule['in'][0]} 예보가 있어 {hazard['name']} 대비 대상입니다. "
                   f"{risks}에 주의하세요.")

    return {"hazard": hazard["code"], "name": hazard["name"], "count": len(items), "provinces": names, "message": message}


def hazard_groups(provinces, hazards=HAZARDS):
    """오늘 걸린 날씨 항목별 묶음입니다. 걸린 도가 많은 항목부터, 같으면 HAZARDS 순서입니다."""

    groups = [hazard_group(hazard, items) for hazard in hazards
              if (items := [item for item in provinces if hazard["code"] in item["hazards"]])]
    return sorted(groups, key=lambda group: -group["count"])


def today_section(as_of, forecast=today_forecast):
    """오늘 대비 항목이 있는 도만 남긴 예보입니다. 예보를 받지 못하면 None(이유는 today_error)입니다.

    checked는 예보를 받은 도 수입니다. provinces가 비어 있으면 '오늘 특이 날씨 없음'입니다(조회 실패와 구분).
    """

    try:
        today = forecast(as_of)
    except Exception as error:  # noqa: BLE001 - 날씨 조회 실패가 나머지 날씨 블록을 막지 않게 합니다.
        return None, f"{type(error).__name__}: {error}"

    if today is None:
        return None, None

    # 한 도도 받지 못했으면(키 오입력·기상청 장애) '특이 날씨 없음'과 구분되도록 오늘 칸을 비우고 이유를 남깁니다.
    if not today["provinces"]:
        kinds = sorted(set((today.get("errors") or {}).values()))
        return None, f"기상청 예보를 한 시도도 받지 못했습니다({', '.join(kinds) or '응답 없음'})."

    provinces = [{**item, "hazards": hazards, "message": province_message(item["province"], item["values"], hazards)}
                 for item in today["provinces"] if (hazards := forecast_hazards(item["values"]))]
    return {**today, "checked": len(today["provinces"]), "provinces": provinces, "groups": hazard_groups(provinces)}, None


def upcoming_hazards(as_of, hazards=HAZARDS):
    """이번 달 계절 항목이 없을 때, 다음 달에 시작하는 계절 항목입니다. 한 달 안에 시작하는 것이 없으면 None(날씨 칸 숨김)."""

    month = as_of.month % 12 + 1
    codes = [hazard["code"] for hazard in hazards if month in hazard["months"]]
    return {"month": month, "codes": codes} if codes else None


def build_weather_guide(connection, as_of, *, forecast=today_forecast):
    """날씨별 주의 사고·대비·관련 사고 소식 블록입니다.

    출력: {"kind": "AGENT_WEATHER", "version", "as_of", "season": [이번 달 계절 항목 code],
           "upcoming": 이번 달 계절 항목이 없을 때 {"month": 다음 달, "codes": [그 달 계절 항목 code]} 또는 None,
           "today": {"date", "base", "source", "checked", "provinces": [대비 항목이 있는 도만 {province, point, values, hazards, message}],
                     "groups": [항목별 묶음 {hazard, name, count, provinces, message}], "errors"} 또는 None,
           "hazards": [{code, name, warnings, forecast, months, risks, advice, sirens, news, press}]}
    today는 발행일이 오늘이고 기상청 키가 있을 때만 채웁니다(과거 날짜는 단기예보로 받을 수 없음).
    """

    hazards = []

    for hazard in HAZARDS:
        hazards.append({
            **{key: hazard[key] for key in ("code", "name", "warnings", "forecast", "months", "risks", "advice")},
            "sirens": load_weather_sirens(connection, hazard["siren"], as_of, hazard.get("types", ())),
            "news": load_weather_news(connection, hazard["news"], as_of, ACCIDENT_NEWS_FEEDS),
            "press": load_weather_news(connection, hazard["news"], as_of, PRESS_FEEDS, accident=False, limit=MAX_PRESS),
        })

    today, today_error = today_section(as_of, forecast)
    season = [hazard["code"] for hazard in HAZARDS if as_of.month in hazard["months"]]
    return {"kind": WEATHER_KIND, "version": WEATHER_VERSION, "as_of": as_of.isoformat(),
            "season": season, "upcoming": None if season else upcoming_hazards(as_of),
            "today": today, **({"today_error": today_error} if today_error else {}), "hazards": hazards}
