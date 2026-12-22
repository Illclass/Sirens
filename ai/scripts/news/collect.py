"""네이버 뉴스 검색 범위를 확인하고 중대 산업재해 기사 원문을 수집합니다."""
import argparse
import json
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import psycopg
from openai import OpenAIError

from app.collectors.news.collector import DEFAULT_QUERIES, DISCOVERY_QUERIES, collect_query, inspect_query
from app.db.news.standalone import collect_standalone_news
from app.db.news.verdicts import collect_verdict_news
from app.news.verdicts import VERDICT_QUERIES


SEOUL = ZoneInfo("Asia/Seoul")


def collect_news(queries, *, since, through, save=False, max_pages=5, max_candidates=80, limit=10, verdicts=False):
    """같은 검색 경로에서 범위를 집계하고 필요할 때 원문을 적재합니다."""
    results = []
    unique_urls = set()
    candidates = {}

    for query in queries:
        if save:
            result, articles = collect_query(query, since=since, max_pages=max_pages)
            candidates.update({url: article for url, article in articles.items()
                               if article["published_at"].astimezone(SEOUL).date() <= through})
            urls = articles
        else:
            result, urls = inspect_query(query, since=since, max_pages=max_pages)

        results.append(result)
        unique_urls.update(urls)

    output = {
        "since": since.isoformat(),
        "unique_urls": len(candidates if save else unique_urls),
        "queries": results,
    }

    if save:
        try:
            output["collection"] = (
                collect_verdict_news(candidates.values(), max_candidates=max_candidates, limit=limit) if verdicts
                else collect_standalone_news(candidates.values(), since=since.date(), until=through,
                                             max_candidates=max_candidates, limit=limit)
            )
        except (OpenAIError, psycopg.Error, ValueError) as error:
            output["collection"] = {"errors": [{"stage": "collection", "error": type(error).__name__}]}

    has_errors = any(result["status"] == "error" for result in results)
    output["status"] = "partial" if has_errors or output.get("collection", {}).get("errors") else "success"
    return output


def collect_recent_news():
    """정기 배치에서 최근 3일간의 독립 중대재해 기사를 적재합니다."""
    through = datetime.now(SEOUL).date()
    since = datetime.combine(through - timedelta(days=2), time.min, SEOUL)
    return collect_news(DISCOVERY_QUERIES, since=since, through=through, save=True)


def collect_recent_verdicts():
    """정기 배치에서 최근 7일간의 송치·기소·판결 기사를 적재하고 사고에 연결합니다."""
    through = datetime.now(SEOUL).date()
    since = datetime.combine(through - timedelta(days=6), time.min, SEOUL)
    return collect_news(VERDICT_QUERIES, since=since, through=through, save=True, max_pages=2,
                        max_candidates=80, limit=15, verdicts=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", action="append",
                        help="기본 검색어를 대체합니다. 여러 번 지정할 수 있습니다.")
    parser.add_argument("--days", type=int, default=14, help="조회 기간 (기본 14일)")
    parser.add_argument("--max-pages", type=int, choices=range(1, 11), default=5, help="검색어당 최대 페이지 수")
    parser.add_argument("--save", action="store_true", help="사이렌과 중복되지 않는 검증 기사를 본문·요약과 함께 저장합니다.")
    parser.add_argument("--through", type=date.fromisoformat, help="검색 종료일(KST, 포함)")
    parser.add_argument("--max-candidates", type=int, default=80, help="본문 확인 최대 후보 수")
    parser.add_argument("--limit", type=int, default=10, help="적재 최대 건수")
    parser.add_argument("--verdicts", action="store_true",
                        help="사고 기사 대신 송치·기소·판결 기사를 모아 원래 사고(사이렌·사고 기사)에 연결합니다.")
    args = parser.parse_args(argv)

    defaults = VERDICT_QUERIES if args.verdicts else DISCOVERY_QUERIES if args.save else DEFAULT_QUERIES
    queries = list(dict.fromkeys(query.strip() for query in (args.query or defaults)))
    if "" in queries:
        parser.error("검색어를 입력하세요.")
    if args.days < 1:
        parser.error("--days는 1 이상이어야 합니다.")
    if args.max_candidates < 1 or args.limit < 1:
        parser.error("--max-candidates와 --limit은 1 이상이어야 합니다.")
    if args.verdicts and not args.save:
        parser.error("--verdicts는 --save와 함께 사용하세요.")
    if args.through is not None and not args.save:
        parser.error("--through는 --save와 함께 사용하세요.")

    try:
        now = datetime.now(SEOUL)
        through = args.through or now.date()
        since = (datetime.combine(through, time.min, SEOUL) - timedelta(days=args.days - 1)
                 if args.save else now - timedelta(days=args.days))
    except OverflowError:
        parser.error("--days가 지원되는 날짜 범위를 벗어났습니다.")

    output = collect_news(
        queries, since=since, through=through, save=args.save, max_pages=args.max_pages,
        max_candidates=args.max_candidates, limit=args.limit, verdicts=args.verdicts,
    )
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return int(output["status"] == "partial")


if __name__ == "__main__":
    raise SystemExit(main())
