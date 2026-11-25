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
    "빠짐·익사": ("익사", "물에 빠져"),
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
SEARCH_ALIASES = (
    ("세라믹패널", "세라믹판넬", "외벽자재"),
    ("성형기프레스", "프레스", "성형기"),
    ("연식숫돌", "연삭숫돌", "연삭기"),
    ("차량형고소작업대", "고소작업대", "고소작업차"),
    ("이동식비계", "이동식작업대"),
    ("가설펜스", "가림막", "안전펜스"),
    ("점검구", "개구부"),
)
TRACKING_FIELDS = {"ref", "input", "outurl", "wlog_tag3", "influxdiv"}
PUBLISHER_HOSTS = {
    "yna.co.kr": {"www", "m"},
    "newsis.com": {"www", "nwww", "mobile", "files"},
    "khan.co.kr": {"www", "m"},
    "newspim.com": {"www", "m", "web3"},
    "ohmynews.com": {"www", "m"},
}
MECHANISMS = {
    "떨어짐": (
        r"추락|(?:작업자|근로자|노동자|재해자)[^.!?]{0,20}떨어[져졌진]"
        r"|(?:옥상|비계|사다리|작업대)(?:위)?에서떨어[져졌진]"
    ),
    "끼임": r"끼[임여였인이]|협착",
    "부딪힘": r"부딪|충돌|치[여였인]|역과",
    "깔림·뒤집힘": r"깔[려렸린림]|전도|전복",
    "맞음": r"맞[아았은고]|낙하|가격",
    "무너짐": r"붕괴|무너[지져졌진]|매몰",
    "질식": r"질식|산소결핍",
    "감전": r"감전",
    "폭발·파열": r"폭발|파열",
    "빠짐·익사": r"익사|물에빠[져졌진]|수중에서숨",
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


def article_identity(url):
    """Compare publisher URLs across tracking, AMP and mobile variants."""
    parts = urlsplit(original_url(url))
    host = parts.hostname
    prefix, _, domain = host.partition(".")
    if prefix in PUBLISHER_HOSTS.get(domain, ()):
        host = domain
    path, query = parts.path.rstrip("/"), parse_qsl(parts.query, keep_blank_values=True)
    if host == "yna.co.kr":
        path = path.replace("/amp/view/", "/view/", 1)
    elif host == "khan.co.kr":
        path = path.removesuffix("/amp")
    elif host == "ohmynews.com":
        article_ids = [(key.lower(), value) for key, value in query if key.lower() == "cntn_cd"]
        if article_ids:
            path, query = "/article", article_ids
    elif host == "newsis.com" and path == "/view_amp.html":
        article_ids = [value for key, value in query if key == "ar_id"]
        if article_ids:
            path, query = f"/view/{article_ids[0]}", []
    elif host == "news.sbs.co.kr":
        query = [(key, value) for key, value in query if key.lower() not in {"cooper", "plink"}]
        if any(key == "news_id" for key, _ in query):
            path = "/news/article"
    return urlunsplit(("", host, path, urlencode(sorted(query)), ""))


def legacy_article_urls(url):
    """Recover URLs used by existing records before canonical identities were introduced."""
    identity = urlsplit(article_identity(url))
    host = identity.hostname
    if host not in {"yna.co.kr", "newsis.com", "khan.co.kr", "newspim.com"}:
        return {url}
    paths = {identity.path}
    if host == "yna.co.kr" and identity.path.startswith("/view/"):
        paths.add("/amp" + identity.path)
    elif host == "khan.co.kr":
        paths.add(identity.path + "/amp")
    aliases = {host, *(f"{prefix}.{host}" for prefix in PUBLISHER_HOSTS[host])}
    variants = {
        urlunsplit(("https", alias, path, identity.query, ""))
        for alias in aliases for path in paths
    }
    if host == "newsis.com" and identity.path.startswith("/view/NISX"):
        article_id = identity.path.removeprefix("/view/")
        variants.add(f"https://mobile.newsis.com/view_amp.html?ar_id={article_id}")
    return {url, *variants}


def accident_clues(accident):
    region_parts = (accident["region"] or "").split()
    region = region_parts[-1] if region_parts else ""
    if len(region_parts) == 1:
        region = re.sub(r"^(?:서울|부산|대구|인천|광주|대전|울산)(?=.{2,}구$)", "", region)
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


def retry_queries(accident, region, objects, words, sites):
    cause = (accident["cause_object"] or "").strip()
    day = accident["accident_date"]
    date_term = f"{day.month}월 {day.day}일"
    description = accident["description"] or ""
    localities = re.findall(r"(?<![가-힣])([가-힣]{2,}(?:읍|면|동))\s*(?=에서|소재|에\s있는)", description)
    location = f"{region} {localities[0]}" if localities else region
    terms = list(dict.fromkeys(term for term in (cause, *objects, *sites) if term))
    queries = [f"{location} {term} {words[0] if words else '작업자'}" for term in terms[:5]]
    queries.extend(f"{location} {word} 근로자 {date_term}" for word in words)
    if words:
        queries.append(f"{region} {words[0]} 작업자 사망")
    return queries


def find_siren_news(accident, *, max_pages=5, broaden=False, search_attempt=None):
    day = accident["accident_date"]
    region, objects, words, sites = accident_clues(accident)
    objects = objects or sites
    mechanisms = expected_mechanisms(accident)
    if not region or not (objects or words):
        return {"status": "insufficient_details", "queries": [], "articles": []}

    attempt = search_attempt if search_attempt is not None else (2 if broaden else 1)
    if attempt > 1:
        objects = list(dict.fromkeys([
            *objects, *(alias for group in SEARCH_ALIASES if set(group).intersection(objects) for alias in group),
        ]))
    if attempt == 2:
        queries = retry_queries(accident, region, objects, words, sites)
    elif attempt == 3:
        terms = words or objects[:2]
        queries = [f"{region} {term} 숨져 {day.month}월 {day.day}일" for term in terms]
        queries.extend(f"{region} {term} 중대재해" for term in (sites or objects)[:2])
    else:
        queries = [f"{region} {obj} 사고" for obj in objects[:2]]
        queries.extend(f"{region} {word} 작업" for word in words)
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
            object_found = any(obj in normalized for obj in objects)
            mechanism_found = any(re.search(pattern, normalized) for pattern in mechanisms.values())
            if not (object_found or ((attempt > 1 or not objects) and mechanism_found)):
                continue
            if not (date_text.search(text) or
                    (article["published_at"].astimezone(SEOUL).date() - day).days <= 1):
                continue
            if not any(compact(word) in normalized for word in (*words, "사망", "숨져", "숨졌", "심정지", "다쳐")):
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
