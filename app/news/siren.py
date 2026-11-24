"""사이렌의 사고일과 현장 단서로 관련 기사 후보를 찾습니다."""
import re
from datetime import datetime, time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from app.collectors.news.collector import collect_query


SEOUL = ZoneInfo("Asia/Seoul")
TYPE_WORDS = {
    "떨어짐": ("추락", "떨어져"),
    "끼임": ("끼임", "끼여"),
    "부딪힘": ("충돌", "치여"),
    "깔림·뒤집힘": ("깔려", "전도"),
    "맞음": ("맞아", "낙하"),
    "무너짐": ("붕괴", "무너져"),
    "질식": ("질식", "심정지"),
    "감전": ("감전",),
    "폭발·파열": ("폭발", "파열"),
}
OBJECT_WORDS = (
    "철구조물", "철판", "사다리", "달비계", "비계", "레미콘",
    "채광창", "물류창고", "종이롤", "용지롤", "지게차", "천장크레인",
    "크레인", "안전난간", "쇠파이프", "굴착기", "굴삭기", "롤러", "클램프",
    "저장탱크", "세라믹패널", "세라믹판넬",
    "낙엽청소", "외벽청소", "방수공사", "진열작업", "비계해체", "도로포장",
)
SITE_WORDS = (
    "대학교", "대학", "공공기관", "시청", "아파트", "조선소", "선박제조",
    "선박건조", "마트", "물류창고", "물류센터", "시멘트", "제지", "금속가공",
)
OBJECT_ALIASES = (
    ("철구조물", "철제구조물", "철판"),
    ("굴착기", "굴삭기"),
    ("용지롤", "종이롤", "롤지"),
    ("안전난간", "쇠파이프"),
    ("클램프", "인양고리", "크레인고리"),
    ("저장탱크", "탱크저장소"),
    ("세라믹패널", "세라믹판넬"),
)
TRACKING_FIELDS = {"ref", "input", "outurl", "wlog_tag3", "influxdiv"}
MECHANISMS = {
    "떨어짐": (
        r"추락|(?:작업자|근로자|노동자|재해자)[^.!?]{0,20}떨어[져졌진]"
        r"|(?:옥상|비계|사다리|작업대)(?:위)?에서떨어[져졌진]"
    ),
    "끼임": r"끼[임여였인]|협착",
    "부딪힘": r"부딪|충돌|치[여였인]|역과",
    "깔림·뒤집힘": r"깔[려렸린림]|전도|전복",
    "맞음": r"맞[아았은고]|낙하|가격",
    "무너짐": r"붕괴|무너[지져졌진]|매몰",
    "질식": r"질식|산소결핍",
    "감전": r"감전",
    "폭발·파열": r"폭발|파열",
}
EXCAVATOR_FALL = r"(?:굴착기|굴삭기)(?:(?:가|는|도)[^.!?]{0,25})?(?:추락|굴러)"

# 한 사고의 경위에 공식 분류와 다른 표현이 함께 명시된 경우만 허용합니다.
MIXED_MECHANISMS = {
    "부딪힘": ("깔림·뒤집힘",),
    "깔림·뒤집힘": ("부딪힘", "맞음"),
    "무너짐": ("떨어짐", "깔림·뒤집힘"),
}


def compact(text):
    return "".join((text or "").split())


def accident_kind(accident):
    return (accident["accident_type"] or "").split("(")[0].strip()


def expected_mechanisms(accident):
    kind = accident_kind(accident)
    if kind not in MECHANISMS:
        return {kind: re.escape(compact(kind))} if kind else {}

    description = compact(accident["description"])
    patterns = {
        label: MECHANISMS[label]
        for label in (kind, *MIXED_MECHANISMS.get(kind, ()))
        if label == kind or re.search(MECHANISMS[label], description)
    }
    if kind == "무너짐" and re.search(EXCAVATOR_FALL, description):
        patterns["떨어짐"] = EXCAVATOR_FALL
    return patterns


def original_url(url):
    """Remove known tracking parameters while retaining publisher article IDs."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("유효한 기사 URL이 아닙니다.")
    if parts.hostname == "news.naver.com" or parts.hostname.endswith(".news.naver.com"):
        raise ValueError("언론사 원문 링크가 필요합니다.")
    params = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
              if not key.lower().startswith("utm_") and key.lower() not in TRACKING_FIELDS]
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, urlencode(params), ""))


def accident_clues(accident):
    region_parts = (accident["region"] or "").split()
    region = region_parts[-1] if region_parts else ""
    if len(region) > 2:
        region = re.sub(r"[시군구]$", "", region)
    description = compact(accident["description"])
    cause = (accident["cause_object"] or "").strip()
    objects = [compact(cause)] if len(compact(cause)) >= 2 else []
    objects.extend(word for word in OBJECT_WORDS if word in description)
    objects = list(dict.fromkeys(objects))
    for aliases in OBJECT_ALIASES:
        if set(aliases).intersection(objects):
            objects.extend(word for word in aliases if word not in objects)

    accident_type = accident_kind(accident)
    words = TYPE_WORDS.get(accident_type, (accident_type,) if accident_type else ())
    sites = tuple(site for site in SITE_WORDS if site in description)
    return region, objects, words, sites


def find_siren_news(accident, *, max_pages=5):
    day = accident["accident_date"]
    region, objects, words, sites = accident_clues(accident)
    objects = objects or sites
    mechanisms = expected_mechanisms(accident)
    if not region or not (objects or words):
        return {"status": "insufficient_details", "queries": [], "articles": []}

    queries = []
    for obj in objects[:2]:
        queries.append(f"{region} {obj} 사고")
    for word in words:
        queries.append(f"{region} {word} 작업")
    since = datetime.combine(day, time.min, tzinfo=SEOUL)
    date_text = re.compile(
        rf"(?<!\d)0?{day.month}\s*(?:월\s*|[./-]\s*)0?{day.day}(?:\s*일|\b)"
    )
    reports, matches = [], {}
    for query in dict.fromkeys(queries):
        report, articles = collect_query(query, since=since, max_pages=max_pages)
        reports.append(report)
        if report["status"] == "page_limit":
            fallback, related = collect_query(query, since=since, max_pages=1, sort="sim")
            reports.append({**fallback, "sort": "sim"})
            articles.update(related)

        for article in articles.values():
            text = " ".join((article["title"], article["description"]))
            normalized = compact(text)
            if region not in normalized:
                continue
            if objects:
                if not any(obj in normalized for obj in objects):
                    continue
            elif not any(re.search(pattern, normalized) for pattern in mechanisms.values()):
                continue
            if not (date_text.search(text) or
                    (article["published_at"].astimezone(SEOUL).date() - day).days <= 1):
                continue
            if not any(word in normalized for word in (*words, "사망", "숨져", "숨졌", "심정지", "다쳐")):
                continue
            try:
                url = original_url(article["url"])
            except ValueError:
                continue
            if article["title"]:
                matches.setdefault(url, {**article, "url": url})

    statuses = {report["status"] for report in reports}
    status = "error" if "error" in statuses else "searched"
    if status == "searched" and "page_limit" in statuses:
        status = "page_limit"
    return {"status": status, "queries": reports, "articles": list(matches.values())}
