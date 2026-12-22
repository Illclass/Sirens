"""원문에서 사이렌 사고와 일치하는 근거를 확인하고 대표 후보를 정렬합니다."""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from app.collectors.news.article import read_article
from app.news.article_kinds import is_roundup
from app.news.siren import MECHANISMS, accident_clues, compact, expected_mechanisms


EVENT_DATE = re.compile(
    r"(?<!\d)(?:(?P<year>20\d{2}|\d{2})\s*년\s*)?"
    r"(?P<month>1[0-2]|0?[1-9])\s*월\s*(?P<day>3[01]|[12]\d|0?[1-9])\s*일"
    r"|(?<![\d:])(?:(?P<numeric_year>20\d{2})[./-])?"
    r"(?P<numeric_month>1[0-2]|0?[1-9])[./-](?P<numeric_day>3[01]|[12]\d|0?[1-9])"
    r"(?=\.(?:\s|\d{1,2}:|$)|\s+\d{1,2}:\d{2})"
    r"|(?P<relative>이날|오늘|전날|어제)(?:\(\d{1,2}일?\))?"
    r"|(?<!\d)(?:(?P<last_month>지난달)\s*)?(?P<bare>3[01]|[12]\d|0?[1-9])\s*일"
    r"(?=\s*(?:오전|오후|낮|새벽|밤|저녁|\d{1,2}:))"
)
EVENT_TIME = re.compile(
    r"(?:(?P<period>오전|오후|낮|새벽|밤|저녁)\s*)?"
    r"(?<!\d)(?P<hour>[01]?\d|2[0-3])\s*(?::\s*(?P<minute>[0-5]\d)|"
    r"시\s*(?P<korean_minute>[0-5]?\d)\s*분|(?P<approximate>시\s*(?:께|쯤|경)))"
)
INVESTIGATION = re.compile(
    r"(?:\n\s*|(?<=[.!?])\s+)(?:경찰|고용노동부|노동당국)(?:과|와|은|는|도)"
    r"[^.\n]{0,100}(?:조사|수사)"
)
FATAL_OUTCOMES = ("사망", "숨져", "숨졌", "숨지", "숨진")
CLUE_VARIANTS = (
    ("압연설비", "압연공정", "대형롤러", "상부롤러", "설비롤러"),
    ("타이어제조공장", "타이어공장", "금호타이어광주공장"),
    ("하수관로", "오수관", "하수도", "관로공사"),
    ("지붕재", "지붕패널", "패널로된지붕", "강판지붕"),
    ("지붕보수", "지붕증축", "지붕작업"),
    ("강관다발", "쇠파이프묶음", "쇠파이프뭉치", "강관파이프"),
    ("성형기프레스", "압축설비", "압착기", "성형기", "프레스"),
    ("주물제조", "선박부품제조", "모래형틀", "주물주조"),
    ("수로철거", "배수로정비", "배수로공사", "배수로작업"),
    ("콘크리트타설", "콘크리트를붓", "펌프카"),
    ("학교증축", "초등학교", "초교", "급식소"),
    ("연식숫돌", "연삭숫돌", "숫돌파편", "그라인더날"),
    ("건조설비", "건조기"),
    ("화학제품제조", "화학제품공장", "화학공장", "생활화학품제조"),
    ("승강로", "승강기통로", "엘리베이터통로"),
    ("빵류제조", "빵제조", "과자제조", "과자공장"),
    ("가축사료제분", "동물사료제조", "사료공장"),
    ("가설펜스", "가설울타리"),
    ("자동차부품제조", "자동차부품공장", "현대성우캐스팅"),
    ("내부청소", "설비를청소", "기계내부를청소"),
    ("피장", "h빔", "에이치빔"),
    ("숙박시설", "펜션"),
    ("공공주택지구", "공공주택건설"),
    ("조관기계", "강관제조프레임", "강관제조설비", "강관제조용프레임"),
    ("금속주조사업장", "금속주조공장"),
    ("석유화학복합시설", "샤힌프로젝트", "석유화학설비"),
    ("공기호스", "송기호스", "공기공급"),
    ("침몰한어선인양", "전복어선인양", "전복선체인양", "어선인양", "전복선박인양", "전복된어선을인양"),
    ("스쿠버잠수", "잠수작업", "잠수부", "잠수사"),
)
CONTEXT_EQUIVALENTS = {
    "부딪힘": {"깔림·뒤집힘": r"깔[려렸린림]|덮쳤", "끼임": MECHANISMS["끼임"]},
    "맞음": {"깔림·뒤집힘": r"깔[려렸린림]", "끼임": MECHANISMS["끼임"]},
    "깔림·뒤집힘": {"떨어짐": MECHANISMS["떨어짐"]},
    "떨어짐": {"무너짐": MECHANISMS["무너짐"], "맞음": MECHANISMS["맞음"]},
    "무너짐": {"맞음": MECHANISMS["맞음"]},
    "끼임": {"깔림·뒤집힘": r"프레임.{0,20}깔린채(?:로)?발견"},
    "빠짐·익사": {"빠짐·익사": r"잠수.{0,120}(?:숨|사망|심정지)"},
}


def event_day(match, published):
    if match["month"] or match["numeric_month"]:
        year = match["year"] or match["numeric_year"]
        year = int(year) if year else (published.year if published else None)
        if year is None:
            return None
        try:
            return date(year + (2000 if year < 100 else 0),
                        int(match["month"] or match["numeric_month"]),
                        int(match["day"] or match["numeric_day"]))
        except ValueError:
            return None
    if published and match["relative"]:
        return published - timedelta(days=match["relative"] in {"전날", "어제"})
    if published and match["bare"]:
        month = published
        if match["last_month"] or int(match["bare"]) > published.day:
            month = published.replace(day=1) - timedelta(days=1)
        try:
            return month.replace(day=int(match["bare"]))
        except ValueError:
            return None
    return None


def time_difference(reported, expected):
    if not reported or not expected:
        return None

    hour = int(reported["hour"])
    minute = int(reported["minute"] or reported["korean_minute"] or 0)
    period = reported["period"]

    if period in {"오후", "낮", "저녁", "밤"} and hour < 12:
        hour += 12
    elif period in {"오전", "새벽"} and hour == 12:
        hour = 0
    elif not period and not reported["minute"] and 1 <= hour <= 12 and not reported["hour"].startswith("0"):
        return None

    return abs((hour - expected.hour) * 60 + minute - expected.minute)


def match_article(accident, published, body):
    region, objects, _, sites = accident_clues(accident)
    expected_types = expected_mechanisms(accident)

    if not region or not expected_types:
        return None

    expected = accident.get("accident_time")
    kind = (accident["accident_type"] or "").split("(")[0].strip()
    description = compact(accident["description"]).lower()
    clues = [group for group in CLUE_VARIANTS if any(word in description for word in group)]
    anchors = list(EVENT_DATE.finditer(body))
    ranks = []

    for index, anchor in enumerate(anchors):
        if event_day(anchor, published) != accident["accident_date"]:
            continue

        end = anchors[index + 1].start() if index + 1 < len(anchors) else len(body)
        passage = body[anchor.end():min(end, anchor.end() + 380)]
        passage = INVESTIGATION.split(passage, maxsplit=1)[0]
        normalized = compact(passage).lower()
        lead = body[max(0, anchor.start() - 220):anchor.start()] if index == 0 else ""
        clue_text = compact(lead + passage).lower()
        matched_objects = [word.lower() for word in objects if word.lower() in clue_text]
        matched_sites = [word.lower() for word in sites if word.lower() in clue_text]

        if region not in clue_text:
            continue

        matched_clues = [
            next(word for word in group if word in clue_text)
            for group in clues
            if any(word in clue_text for word in group)
        ]
        details = set(matched_objects + matched_sites + matched_clues)
        independent_clues = any(a not in b and b not in a for a in details for b in details)

        if (objects or sites) and not details:
            continue

        observed = {label for label, pattern in MECHANISMS.items() if re.search(pattern, normalized)}
        confirmed_types = {label for label, pattern in expected_types.items() if re.search(pattern, normalized)}
        reported = EVENT_TIME.search(passage[:60])
        difference = time_difference(reported, expected)
        time_matches = difference is not None and difference <= 10 and not reported["approximate"]
        approximate_match = (
            difference is not None and difference <= 10 and reported["approximate"] and bool(details)
        )

        if independent_clues and (kind != "떨어짐" or confirmed_types):
            extra = CONTEXT_EQUIVALENTS.get(kind, {})
            confirmed_types.update(label for label, pattern in extra.items() if re.search(pattern, normalized))

        if not confirmed_types or observed.difference(confirmed_types):
            continue

        if difference is not None and not (time_matches or approximate_match):
            # 발견·신고 시각은 사고 시각과 다를 수 있습니다.
            discovery = re.search(r"(?:끼인|깔린)채(?:로)?발견|발견돼신고|신고가.{0,8}접수", normalized)

            if not independent_clues or (difference > 30 and not discovery):
                continue

        if time_matches or approximate_match or independent_clues:
            ranks.append((
                time_matches,
                independent_clues,
                any(word in normalized for word in FATAL_OUTCOMES),
                -anchor.start(),
            ))

    return max(ranks, default=None)


def verify_articles(accident, articles):
    """검증 점수, 읽지 못한 주소, 검증 통과 기사의 본문과 원문 발행일을 돌려줍니다."""

    # 여러 사고를 모은 종합 기사는 이 사고의 근거로 쓰지 않으므로 본문을 읽지 않고 뺍니다.
    articles = [article for article in articles if not is_roundup(article.get("title"))]

    if not articles:
        return {}, set(), {}

    ranks, unreadable, sources = {}, set(), {}

    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = pool.map(read_article, (article["url"] for article in articles))

        for article, page in zip(articles, pages, strict=True):
            url = article["url"]
            body = page[1].replace("\x00", "").strip() if page else ""

            if not body:
                unreadable.add(url)
                continue

            publication = page[0]
            published_day = publication.date() if isinstance(publication, datetime) else publication
            rank = match_article(accident, published_day, body)

            if rank is not None:
                ranks[url] = rank
                sources[url] = {"body_text": body, "original_publication": publication}

    return ranks, unreadable, sources
