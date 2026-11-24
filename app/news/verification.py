"""원문에서 사이렌 사고와 일치하는 근거를 확인하고 대표 후보를 정렬합니다."""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from app.collectors.news.article import read_article
from app.news.siren import MECHANISMS, accident_clues, compact, expected_mechanisms


EVENT_DATE = re.compile(
    r"(?<!\d)(?:(?P<year>20\d{2}|\d{2})\s*년\s*)?"
    r"(?P<month>1[0-2]|0?[1-9])\s*월\s*(?P<day>3[01]|[12]\d|0?[1-9])\s*일"
    r"|(?<![\d:])(?:(?P<numeric_year>20\d{2})[./-])?"
    r"(?P<numeric_month>1[0-2]|0?[1-9])[./-](?P<numeric_day>3[01]|[12]\d|0?[1-9])"
    r"(?=\.(?:\s|\d{1,2}:|$)|\s+\d{1,2}:\d{2})"
    r"|(?P<relative>이날|오늘|전날|어제)(?:\(\d{1,2}일?\))?"
    r"|(?<!\d)(?P<bare>3[01]|[12]\d|0?[1-9])\s*일(?=\s*(?:오전|오후|낮|새벽|밤|저녁))"
)
EVENT_TIME = re.compile(
    r"(?:(?P<period>오전|오후|낮|새벽|밤|저녁)\s*)?"
    r"(?<!\d)(?P<hour>[01]?\d|2[0-3])\s*(?::\s*(?P<minute>[0-5]\d)|"
    r"시\s*(?P<korean_minute>[0-5]?\d)\s*분)"
)
FATAL_OUTCOMES = ("사망", "숨져", "숨졌", "숨지", "숨진")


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
        month = published if int(match["bare"]) <= published.day else published.replace(day=1) - timedelta(days=1)
        try:
            return month.replace(day=int(match["bare"]))
        except ValueError:
            return None
    return None


def match_article(accident, published, body):
    region, objects, _, sites = accident_clues(accident)
    expected_types = expected_mechanisms(accident)
    if not region or not expected_types:
        return None

    expected = accident.get("accident_time")
    anchors = list(EVENT_DATE.finditer(body))
    ranks = []
    for index, anchor in enumerate(anchors):
        if event_day(anchor, published) != accident["accident_date"]:
            continue
        end = anchors[index + 1].start() if index + 1 < len(anchors) else len(body)
        passage = body[anchor.end():min(end, anchor.end() + 280)]
        normalized = compact(passage)
        matched_objects = [word for word in objects if word in normalized]
        matched_sites = [word for word in sites if word in normalized]
        if region not in normalized:
            continue
        if (objects or sites) and not (matched_objects or matched_sites):
            continue
        observed = {label for label, pattern in MECHANISMS.items() if re.search(pattern, normalized)}
        if observed.difference(expected_types):
            continue
        confirmed_types = {label for label, pattern in expected_types.items() if re.search(pattern, normalized)}
        if not confirmed_types or observed.difference(confirmed_types):
            continue

        reported = EVENT_TIME.search(passage[:60])
        time_matches = False
        if reported and expected:
            hour, minute = int(reported["hour"]), int(reported["minute"] or reported["korean_minute"])
            if reported["period"] in {"오후", "낮", "저녁", "밤"} and hour < 12:
                hour += 12
            elif reported["period"] in {"오전", "새벽"} and hour == 12:
                hour = 0
            ambiguous_clock = (
                not reported["period"] and reported["korean_minute"] and 1 <= hour <= 12
            )
            time_matches = not ambiguous_clock and abs((hour - expected.hour) * 60 + minute - expected.minute) <= 10
            if not time_matches and not ambiguous_clock:
                continue
        independent_clues = any(
            obj not in site and site not in obj for obj in matched_objects for site in matched_sites
        )
        if time_matches or independent_clues:
            ranks.append((time_matches, independent_clues,
                          any(word in normalized for word in FATAL_OUTCOMES), -anchor.start()))
    return max(ranks, default=None)


def verify_articles(accident, articles):
    if not articles:
        return {}, set()
    # 본문은 이 실행에서만 사용하고 검증 점수와 원문 URL만 돌려줍니다.
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = pool.map(read_article, (article["url"] for article in articles))
        ranks, unreadable = {}, set()
        for article, page in zip(articles, pages, strict=True):
            if page and page[1]:
                rank = match_article(accident, *page)
                if rank is not None:
                    ranks[article["url"]] = rank
            else:
                unreadable.add(article["url"])
    return ranks, unreadable
