"""사이렌 한 건의 기사 검색과 원문 검증을 실행합니다."""
from app.collectors.news.web import search_web_news
from app.news.siren import find_siren_news
from app.news.verification import verify_articles


NAVER_SEARCH_ATTEMPTS = 3
VERIFIED_RELATIONS = {"RELATED_NEWS", "REPRESENTATIVE_NEWS"}


def search_and_verify_news(accident, previous):
    """네이버 검색 결과를 차례로 검증하고, 필요하면 외부 검색을 실행합니다."""
    articles_by_url = {}
    verified = {}
    unreadable = set()
    errors = []
    naver_attempts = 0
    limited = False
    external_searched = False

    def review_candidates(candidates):
        new_articles = []

        for article in candidates:
            url = article["url"]

            if url not in articles_by_url:
                articles_by_url[url] = article
                new_articles.append(article)

        if new_articles:
            ranks, inaccessible, bodies = verify_articles(accident, new_articles)
            verified.update(ranks)
            unreadable.update(inaccessible)

            for url, body in bodies.items():
                articles_by_url[url] = {**articles_by_url[url], "body_text": body}

    existing = [
        {"url": url, "title": title, "feed": feed}
        for url, title, _, feed in previous
    ]
    verified.update((url, ()) for url, _, kind, _ in previous if kind in VERIFIED_RELATIONS)
    external_error = None

    if verified:
        articles_by_url.update((article["url"], article) for article in existing if article["url"] in verified)
    elif accident["accident_date"]:
        for attempt in range(1, NAVER_SEARCH_ATTEMPTS + 1):
            result = find_siren_news(accident, search_attempt=attempt)

            if result["status"] == "insufficient_details":
                break

            naver_attempts += 1
            limited |= any(query["status"] == "page_limit" for query in result["queries"])
            failures = [query for query in result["queries"] if query["status"] == "error"]

            if failures:
                errors.append({"naver_attempt": attempt, "queries": failures})

            candidates = list(result["articles"])

            if attempt == 1:
                candidates.extend(existing)

            review_candidates(candidates)

            if verified:
                break

        if naver_attempts == NAVER_SEARCH_ATTEMPTS and not verified:
            external_searched = True
            external, external_error = search_web_news(accident)

            if external_error:
                errors.append({"external_search": external_error})

            review_candidates(external)

    if verified:
        outcome = "verified"
    elif external_error:
        outcome = "external_search_incomplete"
    elif not naver_attempts:
        outcome = "insufficient_details"
    elif unreadable:
        outcome = "verification_incomplete"
    else:
        outcome = "no_verified_articles"

    return {
        "outcome": outcome,
        "articles": list(articles_by_url.values()),
        "verified": verified,
        "naver_attempts": naver_attempts,
        "limited": limited,
        "external_searched": external_searched,
        "errors": errors,
    }
