"""네이버 뉴스 최신순 조회 범위를 검색어별 집계로 확인합니다."""
import argparse
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.collectors.news.collector import DEFAULT_QUERIES, inspect_query


SEOUL = ZoneInfo("Asia/Seoul")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", action="append",
                        help="기본 검색어를 대체합니다. 여러 번 지정할 수 있습니다.")
    parser.add_argument("--days", type=int, default=14, help="조회 기간 (기본 14일)")
    parser.add_argument("--max-pages", type=int, choices=range(1, 11), default=5, help="검색어당 최대 페이지 수")
    args = parser.parse_args(argv)

    queries = list(dict.fromkeys(query.strip() for query in (args.query or DEFAULT_QUERIES)))
    if "" in queries:
        parser.error("검색어를 입력하세요.")
    if args.days < 1:
        parser.error("--days는 1 이상이어야 합니다.")

    try:
        since = datetime.now(SEOUL) - timedelta(days=args.days)
    except OverflowError:
        parser.error("--days가 지원되는 날짜 범위를 벗어났습니다.")

    results = []
    unique_urls = set()
    for query in queries:
        result, urls = inspect_query(query, since=since, max_pages=args.max_pages)
        results.append(result)
        unique_urls.update(urls)

    print(json.dumps({
        "since": since.isoformat(),
        "unique_urls": len(unique_urls),
        "queries": results,
    }, ensure_ascii=False, indent=2))
    return int(any(result["status"] == "error" for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
