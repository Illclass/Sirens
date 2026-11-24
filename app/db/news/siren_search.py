"""신규 사이렌의 뉴스 검색 대기열과 기사 연결을 저장합니다."""
import hashlib
import os

import psycopg
from dotenv import load_dotenv

from app.collectors.news.client import NEWS_API_URL
from app.collectors.news.web import WEB_NEWS_FEED, WEB_SEARCH_URL, search_web_news
from app.news.siren import article_identity, find_siren_news, legacy_article_urls
from app.news.verification import verify_articles
from app.paths import ENV_FILE


NAVER_SEARCH_ATTEMPTS = 3
VERIFIED_RELATIONS = {"RELATED_NEWS", "REPRESENTATIVE_NEWS"}
NEWS_FEEDS = {
    "NAVER_NEWS": ("NAVER", "네이버 뉴스 검색", NEWS_API_URL),
    WEB_NEWS_FEED: ("OPENAI", "외부 웹 뉴스 검색", WEB_SEARCH_URL),
}


def search_and_verify_news(accident, previous):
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
            ranks, inaccessible = verify_articles(accident, new_articles)
            verified.update(ranks)
            unreadable.update(inaccessible)

    existing = [{"url": url, "title": title, "feed": feed} for url, title, _, feed in previous]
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
            review_candidates([*result["articles"], *existing] if attempt == 1 else result["articles"])
            if verified:
                break
        else:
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
        "outcome": outcome, "articles": list(articles_by_url.values()), "verified": verified,
        "naver_attempts": naver_attempts, "limited": limited, "external_searched": external_searched,
        "errors": errors,
    }


def stored_news(connection, content_id):
    return connection.execute(
        """
        SELECT d.source_url, d.title, r.relation_type, f.code
        FROM public.content_relation r
        JOIN public.content_document cd ON cd.content_id = r.related_content_id AND cd.item_key = 'article'
        JOIN public.source_document d ON d.document_id = cd.document_id
        JOIN public.source_feed f ON f.feed_id = d.feed_id AND f.code = ANY(%s)
        WHERE r.source_content_id = %s
          AND r.relation_type IN ('RELATED_NEWS_CANDIDATE', 'RELATED_NEWS', 'REPRESENTATIVE_NEWS')
        """,
        (list(NEWS_FEEDS), content_id),
    ).fetchall()


def link_articles(connection, content_id, articles, *, verified=None, representative=None):
    if not articles:
        return 0

    # Both search sources can find the same article at the same time.
    connection.execute("SELECT pg_advisory_xact_lock(hashtextextended('sirens.news.articles', 0))")
    feed_ids = {}
    stored_urls = {article_identity(url): url for url, _, _, _ in stored_news(connection, content_id)}
    linked = 0
    verified = verified or {}

    for article in sorted(articles, key=lambda article: article["url"]):
        url = article["url"]
        identity = article_identity(url)
        stored_url = stored_urls.get(identity, url)
        external_id = hashlib.sha256(identity.encode()).hexdigest()
        prior_ids = [hashlib.sha256(variant.encode()).hexdigest() for variant in legacy_article_urls(stored_url)]
        title = article["title"]
        document = connection.execute(
            """
            SELECT d.document_id
            FROM public.source_document d JOIN public.source_feed f USING (feed_id)
            WHERE f.code = ANY(%s) AND d.external_id = ANY(%s)
              AND d.document_kind = 'NEWS_ARTICLE'
            ORDER BY (d.source_url = %s) DESC, d.document_id LIMIT 1
            """,
            (list(NEWS_FEEDS), [external_id, *prior_ids], stored_url),
        ).fetchone()
        if document:
            document_id = document[0]
        else:
            feed = article.get("feed", "NAVER_NEWS")
            if feed not in feed_ids:
                feed_ids[feed] = connection.execute(
                    """
                    INSERT INTO public.source_feed (code, organization, name, dataset_type, list_url)
                    VALUES (%s, %s, %s, 'NEWS', %s)
                    ON CONFLICT (code) DO UPDATE SET updated_at = now()
                    RETURNING feed_id
                    """,
                    (feed, *NEWS_FEEDS[feed]),
                ).fetchone()[0]
            document_id = connection.execute(
                """
                INSERT INTO public.source_document
                    (feed_id, external_id, source_url, title, document_kind, processing_status)
                VALUES (%s, %s, %s, %s, 'NEWS_ARTICLE', 'processed')
                ON CONFLICT (feed_id, external_id) DO UPDATE SET updated_at = now()
                RETURNING document_id
                """,
                (feed_ids[feed], external_id, url, title),
            ).fetchone()[0]
        existing = connection.execute(
            """
            SELECT content_id FROM public.content_document
            WHERE document_id = %s AND item_key = 'article'
            """,
            (document_id,),
        ).fetchone()
        if existing is None:
            news_id = connection.execute(
                """
                INSERT INTO public.content (content_type, title, content_date)
                VALUES ('NEWS', %s, now()) RETURNING content_id
                """,
                (title[:500],),
            ).fetchone()[0]
            connection.execute(
                """
                INSERT INTO public.content_document (content_id, document_id, item_key)
                VALUES (%s, %s, 'article')
                """,
                (news_id, document_id),
            )
        else:
            news_id = existing[0]

        linked += connection.execute(
            """
            INSERT INTO public.content_relation (source_content_id, related_content_id, relation_type)
            VALUES (%s, %s, %s)
            ON CONFLICT (source_content_id, related_content_id) DO NOTHING
            """,
            (content_id, news_id,
             "RELATED_NEWS" if article["url"] in verified else "RELATED_NEWS_CANDIDATE"),
        ).rowcount

        if article["url"] in verified:
            connection.execute(
                """
                UPDATE public.content_relation SET relation_type = 'RELATED_NEWS'
                WHERE source_content_id = %s AND related_content_id = %s
                  AND relation_type = 'RELATED_NEWS_CANDIDATE'
                """,
                (content_id, news_id),
            )
        if article["url"] == representative and article["url"] in verified:
            connection.execute(
                """
                UPDATE public.content_relation AS relation SET relation_type = 'REPRESENTATIVE_NEWS'
                WHERE source_content_id = %s AND related_content_id = %s
                  AND relation_type = 'RELATED_NEWS'
                  AND NOT EXISTS (
                      SELECT 1 FROM public.content_relation
                      WHERE source_content_id = relation.source_content_id
                        AND relation_type = 'REPRESENTATIVE_NEWS'
                  )
                """,
                (content_id, news_id),
            )

    if feed_ids:
        connection.execute(
            "UPDATE public.source_feed SET last_success_at = now() WHERE feed_id = ANY(%s)",
            (list(feed_ids.values()),),
        )
    return linked


def process_pending_news(*, siren_id=None, retry_now=False):
    """사이렌마다 검색과 원문 검증을 한 배치 안에서 완료합니다."""
    load_dotenv(ENV_FILE)
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")
    if retry_now and siren_id is None:
        raise ValueError("즉시 재시도할 사이렌 ID가 필요합니다.")

    summary = {
        "status": "success", "searched": 0, "naver_attempts": 0, "linked": 0, "verified": 0,
        "awaiting_review": 0, "review_exhausted": 0, "external_searched": 0,
        "skipped": 0, "limited": 0, "errors": [],
    }
    with psycopg.connect(database_url, connect_timeout=5, autocommit=True) as connection:
        if connection.execute("SELECT to_regclass('public.siren_news_search')").fetchone()[0] is None:
            return {**summary, "status": "schema_missing"}
        columns = connection.execute(
            """
            SELECT count(*) FROM pg_attribute
            WHERE attrelid = 'public.siren_news_search'::regclass
              AND attname IN ('next_attempt_at', 'review_retries') AND NOT attisdropped
            """
        ).fetchone()[0]
        if columns != 2:
            return {**summary, "status": "partial", "errors": [{"error": "news_schema_upgrade_required"}]}

        pending = connection.execute(
            """
            SELECT siren_id FROM public.siren_news_search
            WHERE (%s OR finished_at IS NULL) AND (%s::uuid IS NULL OR siren_id = %s::uuid)
            ORDER BY queued_at, siren_id
            """,
            (retry_now, siren_id, siren_id),
        ).fetchall()
        for (siren_id,) in pending:
            try:
                with connection.transaction():
                    row = connection.execute(
                        """
                        SELECT s.content_id, s.accident_date, s.accident_time,
                               s.region, s.cause_object, s.description, t.name
                        FROM public.siren_news_search AS job
                        JOIN public.sirens AS s ON s.id = job.siren_id
                        LEFT JOIN public.accident_types AS t ON t.id = s.accident_type_id
                        WHERE job.siren_id = %s AND (%s OR job.finished_at IS NULL)
                        FOR UPDATE OF job SKIP LOCKED
                        """,
                        (siren_id, retry_now),
                    ).fetchone()
                    if row is None:
                        continue
                    content_id, day, clock, region, cause, description, accident_type = row
                    accident = {
                        "accident_date": day, "accident_time": clock, "region": region, "cause_object": cause,
                        "description": description, "accident_type": accident_type,
                    }
                    previous = stored_news(connection, content_id) if day else []
                    if retry_now and any(kind in VERIFIED_RELATIONS for _, _, kind, _ in previous):
                        continue
                    result = search_and_verify_news(accident, previous)
                    articles = result["articles"]
                    verified = result["verified"]
                    representative = max(sorted(verified), key=verified.get, default=None)
                    linked = link_articles(connection, content_id, articles, verified=verified,
                                           representative=representative)
                    outcome = result["outcome"]
                    attempts = result["naver_attempts"]
                    connection.execute(
                        """
                        UPDATE public.siren_news_search
                        SET attempts = attempts + %s, outcome = %s,
                            review_retries = review_retries + %s, next_attempt_at = NULL,
                            finished_at = clock_timestamp()
                        WHERE siren_id = %s
                        """,
                        (attempts, outcome, max(0, attempts - 1), siren_id),
                    )
                summary["linked"] += linked
                summary["verified"] += len(verified)
                summary["searched"] += attempts > 0
                summary["naver_attempts"] += attempts
                summary["external_searched"] += result["external_searched"]
                summary["awaiting_review"] += len(articles) - len(verified)
                summary["review_exhausted"] += outcome in {
                    "no_verified_articles", "verification_incomplete", "external_search_incomplete",
                }
                summary["skipped"] += outcome == "insufficient_details"
                summary["limited"] += result["limited"]
                summary["errors"].extend({"siren_id": str(siren_id), **error} for error in result["errors"])
            except psycopg.Error as error:
                summary["errors"].append({"siren_id": str(siren_id), "error": type(error).__name__})

    if summary["errors"]:
        summary["status"] = "partial"
    return summary
