"""발행 시각을 기준으로 네이버 뉴스 조회 범위를 집계합니다."""
from email.utils import parsedate_to_datetime

import requests

from app.collectors.news.client import search_news


PAGE_SIZE = 100
DEFAULT_QUERIES = (
    "작업자 추락 사망", "공장 끼임 사고",
    "노동자 추락", "근로자 떨어져 숨져", "작업자 깔려 숨져",
    "공장 구조물 낙하 사망", "작업자 맞아 숨져", "공사장 굴삭기 사고",
    "작업자 치여 숨져", "작업자 질식 심정지",
)
DISCOVERY_QUERIES = (
    *DEFAULT_QUERIES,
    "근로자 작업 중 중상", "공사장 감전 사망",
    "사업장 폭발 노동자 사망", "공장 화재 작업자 사망",
)


def collect_query(query, *, since, max_pages, sort="date"):
    articles = {}
    result = {
        "query": query,
        "pages": 0,
        "in_window": 0,
        "invalid_dates": 0,
        "missing_urls": 0,
        "status": "page_limit",
    }
    for start in range(1, max_pages * PAGE_SIZE, PAGE_SIZE):
        try:
            items = search_news(query, top_k=PAGE_SIZE, sort=sort, start=start)
        except (requests.RequestException, KeyError, ValueError) as error:
            result["status"] = "error"
            result["error"] = type(error).__name__
            if isinstance(error, requests.HTTPError) and error.response is not None:
                result["http_status"] = error.response.status_code
            break

        result["pages"] += 1
        reached_cutoff = False
        for item in items:
            try:
                published_at = parsedate_to_datetime(item["published_at"] or "")
                if published_at.tzinfo is None:
                    raise ValueError("시간대 누락")
            except (ValueError, OverflowError):
                result["invalid_dates"] += 1
                continue

            if published_at < since:
                reached_cutoff = True
                continue

            result["in_window"] += 1
            if item["url"]:
                articles.setdefault(item["url"], {**item, "published_at": published_at})
            else:
                result["missing_urls"] += 1

        if reached_cutoff and sort == "date":
            result["status"] = "cutoff_reached"
            break
        if len(items) < PAGE_SIZE:
            result["status"] = "results_exhausted"
            break

    result["unique_urls"] = len(articles)
    return result, articles


def inspect_query(query, *, since, max_pages):
    result, articles = collect_query(query, since=since, max_pages=max_pages)
    return result, set(articles)
