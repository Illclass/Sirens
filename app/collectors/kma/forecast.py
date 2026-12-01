"""기상청 단기예보로 오늘 도별 날씨 값을 받습니다(공공데이터포털 단기예보 조회서비스).

- 도마다 도청 소재지 한 지점의 격자(nx, ny)를 씁니다. 위경도를 기상청 격자로 바꾸는 식은 기상청 공개 변환식입니다.
- 새벽 05시 발표분(05:10경 제공)을 씁니다. 그보다 이르면 전날 23시 발표분을 씁니다(둘 다 오늘 예보 포함).
- 하루 값으로 묶습니다: 강수량 합(PCP), 강수형태(PTY: 눈·비/눈·비), 최고·최저기온(TMX·TMN, 없으면 TMP 최대·최소), 최대 풍속(WSD).
- 05시 발표분에는 오늘 최저기온(TMN, 06시)이 없어 같은 날 02시 발표분의 TMN을 함께 씁니다. 06시 이후 기온만으로
  최저를 잡으면 새벽 최저를 놓쳐 한파를 덜 잡습니다.
- 키는 .env의 KMA_SERVICE_KEY(공공데이터포털 '디코딩' 인증키)입니다. 없으면 조회하지 않습니다.
"""
import math
import os
import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import requests

API_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
KEY_ENV = "KMA_SERVICE_KEY"
TIMEOUT = 10
KST = ZoneInfo("Asia/Seoul")
# 05시 발표분이 제공되는 시각입니다(발표 후 약 10분).
MORNING_READY = time(5, 15)

# 도 약칭 → (대표 지점, 위도, 경도). 도청 소재지입니다.
PROVINCE_POINTS = {
    "서울": ("서울", 37.5665, 126.9780), "부산": ("부산", 35.1796, 129.0756), "대구": ("대구", 35.8714, 128.6014),
    "인천": ("인천", 37.4563, 126.7052), "광주": ("광주", 35.1595, 126.8526), "대전": ("대전", 36.3504, 127.3845),
    "울산": ("울산", 35.5384, 129.3114), "세종": ("세종", 36.4800, 127.2890), "경기": ("수원", 37.2752, 127.0095),
    "강원": ("춘천", 37.8813, 127.7298), "충북": ("청주", 36.6424, 127.4890), "충남": ("홍성", 36.6588, 126.6728),
    "전북": ("전주", 35.8242, 127.1480), "전남": ("무안", 34.8161, 126.4629), "경북": ("안동", 36.5760, 128.5056),
    "경남": ("창원", 35.2383, 128.6924), "제주": ("제주", 33.4996, 126.5312),
}
PRECIPITATION_TYPES = {"1": "비", "2": "비/눈", "3": "눈", "4": "비"}


def grid(latitude, longitude):
    """위경도를 기상청 단기예보 격자(nx, ny)로 바꿉니다(기상청 람베르트 정각원추 변환식)."""

    radius, spacing = 6371.00877, 5.0
    standard1, standard2, origin_lon, origin_lat, x0, y0 = 30.0, 60.0, 126.0, 38.0, 43, 136
    degree = math.pi / 180.0
    re_ = radius / spacing
    slat1, slat2 = standard1 * degree, standard2 * degree
    olon, olat = origin_lon * degree, origin_lat * degree
    sn = math.log(math.cos(slat1) / math.cos(slat2)) / math.log(
        math.tan(math.pi * 0.25 + slat2 * 0.5) / math.tan(math.pi * 0.25 + slat1 * 0.5))
    sf = math.tan(math.pi * 0.25 + slat1 * 0.5) ** sn * math.cos(slat1) / sn
    ro = re_ * sf / math.tan(math.pi * 0.25 + olat * 0.5) ** sn
    ra = re_ * sf / math.tan(math.pi * 0.25 + latitude * degree * 0.5) ** sn
    theta = longitude * degree - olon
    theta = (theta - 2 * math.pi if theta > math.pi else theta + 2 * math.pi if theta < -math.pi else theta) * sn
    return math.floor(ra * math.sin(theta) + x0 + 0.5), math.floor(ro - ra * math.cos(theta) + y0 + 0.5)


def base_time(now):
    """조회할 발표 시각입니다. 05:15 이후면 오늘 05시, 그 전이면 전날 23시 발표분입니다."""

    now = now.astimezone(KST)

    if now.time() >= MORNING_READY:
        return now.date(), "0500"

    return now.date() - timedelta(days=1), "2300"


def precipitation_mm(value):
    """PCP 글자를 mm로 바꿉니다. 범위·이상은 아래 값, '1mm 미만'은 0.5로 봅니다."""

    value = (value or "").strip()

    if not value or "없음" in value:
        return 0.0

    if "미만" in value:
        return 0.5

    number = re.search(r"\d+(?:\.\d+)?", value)
    return float(number.group(0)) if number else 0.0


def morning_low(items, day):
    """그날 TMN(일 최저기온)입니다. 없으면 None입니다."""

    target = day.strftime("%Y%m%d")

    for item in items:
        if item.get("category") == "TMN" and item.get("fcstDate") == target:
            try:
                return float(item["fcstValue"])
            except (TypeError, ValueError):
                return None

    return None


def daily_values(items, day):
    """한 지점의 예보 항목에서 그날 하루 값을 묶습니다. 그날 항목이 없으면 None입니다."""

    target = day.strftime("%Y%m%d")
    rows = [item for item in items if item.get("fcstDate") == target]

    if not rows:
        return None

    def values(category):
        return [item["fcstValue"] for item in rows if item.get("category") == category]

    def numbers(category):
        found = []
        for value in values(category):
            try:
                found.append(float(value))
            except (TypeError, ValueError):
                continue
        return found

    types = {PRECIPITATION_TYPES[value] for value in values("PTY") if value in PRECIPITATION_TYPES}
    kind = "눈" if "눈" in types else "비/눈" if "비/눈" in types else "비" if "비" in types else None
    temperatures = numbers("TMP")
    highs, lows, winds = numbers("TMX") or temperatures, numbers("TMN") or temperatures, numbers("WSD")
    return {
        "precipitation_mm": round(sum(precipitation_mm(value) for value in values("PCP")), 1),
        "precipitation_type": kind,
        "max_temperature_c": max(highs) if highs else None,
        "min_temperature_c": min(lows) if lows else None,
        "wind_speed_ms": max(winds) if winds else None,
    }


def fetch_items(key, nx, ny, base_date, base_hour, *, session=requests):
    response = session.get(API_URL, params={
        "serviceKey": key, "pageNo": 1, "numOfRows": 1000, "dataType": "JSON",
        "base_date": base_date.strftime("%Y%m%d"), "base_time": base_hour, "nx": nx, "ny": ny,
    }, timeout=TIMEOUT)
    response.raise_for_status()
    body = response.json()["response"]
    code = body["header"]["resultCode"]

    if code != "00":
        raise ValueError(f"기상청 응답 코드 {code}: {body['header'].get('resultMsg')}")

    return body["body"]["items"]["item"]


def today_forecast(as_of, *, now=None, key=None, fetch=fetch_items):
    """발행일(오늘)의 도별 하루 예보 값입니다.

    출력: {"date", "base", "source", "provinces": [{"province", "point", "values"}], "errors": {도: 사유}} 또는
          None(키가 없거나 발행일이 오늘이 아님: 과거 날짜는 단기예보로 받을 수 없음)
    """

    key = key or os.getenv(KEY_ENV)
    now = now or datetime.now(KST)

    if not key or as_of != now.astimezone(KST).date():
        return None

    base_date, base_hour = base_time(now)
    provinces, errors = [], {}

    for province, (point, latitude, longitude) in PROVINCE_POINTS.items():
        nx, ny = grid(latitude, longitude)
        try:
            items = fetch(key, nx, ny, base_date, base_hour)
            values = daily_values(items, as_of)
        except (requests.RequestException, KeyError, TypeError, ValueError) as error:
            errors[province] = type(error).__name__
            continue

        if values is not None and morning_low(items, as_of) is None and base_hour == "0500":
            # 05시 발표분에 없는 오늘 TMN을 02시 발표분에서 가져옵니다. 실패하면 06시 이후 기온 최저를 그대로 씁니다.
            try:
                low = morning_low(fetch(key, nx, ny, base_date, "0200"), as_of)
            except (requests.RequestException, KeyError, TypeError, ValueError):
                low = None

            if low is not None:
                values["min_temperature_c"] = min(low, values["min_temperature_c"]) \
                    if values["min_temperature_c"] is not None else low

        if values is not None:
            provinces.append({"province": province, "point": point, "values": values})

    return {"date": as_of.isoformat(), "base": f"{base_date.isoformat()} {base_hour[:2]}:{base_hour[2:]}",
            "source": "기상청 단기예보", "provinces": provinces, "errors": errors}

