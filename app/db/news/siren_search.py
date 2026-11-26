"""신규 사이렌의 뉴스 검색 대기열과 기사 연결을 저장합니다."""
import hashlib
import os

import psycopg
from dotenv import load_dotenv
from openai import OpenAIError

from app.collectors.news.client import NEWS_API_URL
from app.collectors.news.web import WEB_NEWS_FEED, WEB_SEARCH_URL
from app.news.pipeline import VERIFIED_RELATIONS, search_and_verify_news
from app.news.siren import article_identity, legacy_article_urls
from app.news.summary import summarize_article
from app.paths import ENV_FILE


NEWS_FEEDS = {
    "NAVER_NEWS": ("NAVER", "네이버 뉴스 검색", NEWS_API_URL),
    WEB_NEWS_FEED: ("OPENAI", "외부 웹 뉴스 검색", WEB_SEARCH_URL),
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
    """같은 사고로 검증된 대표 기사 한 건과 본문을 저장합니다."""

    verified = verified or {}
    candidates = {article["url"]: article for article in articles if article["url"] in verified}

    if not candidates:
        return 0

    if representative not in candidates:
        representative = max(sorted(candidates), key=verified.get)

    # 두 검색 출처에서 같은 기사를 동시에 찾을 수 있습니다.
    connection.execute("SELECT pg_advisory_xact_lock(hashtextextended('sirens.news.articles', 0))")
    feed_id = None
    existing_links = stored_news(connection, content_id)
    existing_verified = {
        article_identity(url)
        for url, _, kind, _ in existing_links
        if kind in VERIFIED_RELATIONS
    }

    if existing_verified and article_identity(representative) not in existing_verified:
        return 0

    stored_urls = {article_identity(url): url for url, _, _, _ in existing_links}
    article = candidates[representative]
    url = article["url"]
    identity = article_identity(url)
    stored_url = stored_urls.get(identity, url)
    external_id = hashlib.sha256(identity.encode()).hexdigest()
    prior_ids = [
        hashlib.sha256(variant.encode()).hexdigest()
        for variant in legacy_article_urls(stored_url)
    ]
    title = article["title"]
    body = article.get("body_text")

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

        if body:
            connection.execute(
                """
                UPDATE public.source_document SET body_text = %s, updated_at = now()
                WHERE document_id = %s AND nullif(btrim(body_text), '') IS NULL
                """,
                (body, document_id),
            )
    else:
        feed = article.get("feed", "NAVER_NEWS")

        feed_id = connection.execute(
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
                (feed_id, external_id, source_url, title, body_text, document_kind, processing_status)
            VALUES (%s, %s, %s, %s, %s, 'NEWS_ARTICLE', 'processed')
            ON CONFLICT (feed_id, external_id) DO UPDATE SET
                body_text = CASE WHEN nullif(btrim(source_document.body_text), '') IS NULL
                                 THEN EXCLUDED.body_text ELSE source_document.body_text END,
                updated_at = now()
            RETURNING document_id
            """,
            (feed_id, external_id, url, title, body),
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

    linked = connection.execute(
        """
        INSERT INTO public.content_relation (source_content_id, related_content_id, relation_type)
        VALUES (%s, %s, 'REPRESENTATIVE_NEWS')
        ON CONFLICT (source_content_id, related_content_id) DO NOTHING
        """,
        (content_id, news_id),
    ).rowcount

    connection.execute(
        """
        UPDATE public.content_relation SET relation_type = 'REPRESENTATIVE_NEWS'
        WHERE source_content_id = %s AND related_content_id = %s
          AND relation_type IN ('RELATED_NEWS_CANDIDATE', 'RELATED_NEWS')
        """,
        (content_id, news_id),
    )

    if feed_id is not None:
        connection.execute(
            "UPDATE public.source_feed SET last_success_at = now() WHERE feed_id = %s",
            (feed_id,),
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
        "status": "success",
        "searched": 0,
        "naver_attempts": 0,
        "linked": 0,
        "verified": 0,
        "awaiting_review": 0,
        "review_exhausted": 0,
        "external_searched": 0,
        "skipped": 0,
        "limited": 0,
        "article_summaries": 0,
        "errors": [],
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

        for (job_siren_id,) in pending:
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
                        (job_siren_id, retry_now),
                    ).fetchone()

                    if row is None:
                        continue

                    content_id, day, clock, region, cause, description, accident_type = row
                    accident = {
                        "accident_date": day,
                        "accident_time": clock,
                        "region": region,
                        "cause_object": cause,
                        "description": description,
                        "accident_type": accident_type,
                    }
                    previous = stored_news(connection, content_id) if day else []

                    if retry_now and any(kind in VERIFIED_RELATIONS for _, _, kind, _ in previous):
                        continue

                    result = search_and_verify_news(accident, previous)
                    articles = result["articles"]
                    verified = result["verified"]
                    representative = max(sorted(verified), key=verified.get, default=None)

                    linked = link_articles(
                        connection, content_id, articles, verified=verified, representative=representative,
                    )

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
                        (attempts, outcome, max(0, attempts - 1), job_siren_id),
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
                summary["errors"].extend({"siren_id": str(job_siren_id), **error} for error in result["errors"])

            except psycopg.Error as error:
                summary["errors"].append({"siren_id": str(job_siren_id), "error": type(error).__name__})

        # 기사 연결을 먼저 확정하고 요약은 별도로 저장합니다. 실패한 요약은 다음 배치에서 다시 시도합니다.
        try:
            summarized, failures = fill_missing_article_summaries(connection, siren_id=siren_id)
            summary["article_summaries"] = summarized
            summary["errors"].extend(failures)
        except psycopg.Error as error:
            summary["errors"].append({"stage": "article_summary", "error": type(error).__name__})

    if summary["errors"]:
        summary["status"] = "partial"

    return summary


def fill_missing_article_summaries(connection, *, siren_id=None):
    """검증 후 연결된 기사에 저장된 본문으로 화면용 요약을 채웁니다."""
    articles = connection.execute(
        """
        SELECT d.document_id, d.title, d.body_text
        FROM public.source_document d JOIN public.source_feed f USING (feed_id)
        WHERE f.code = ANY(%s) AND d.document_kind = 'NEWS_ARTICLE'
          AND nullif(btrim(d.body_text), '') IS NOT NULL
          AND nullif(btrim(d.summary), '') IS NULL
          AND EXISTS (
              SELECT 1
              FROM public.content_document cd
              JOIN public.content_relation r ON r.related_content_id = cd.content_id
              JOIN public.sirens s ON s.content_id = r.source_content_id
              WHERE cd.document_id = d.document_id AND cd.item_key = 'article'
                AND r.relation_type = 'REPRESENTATIVE_NEWS'
                AND (%s::uuid IS NULL OR s.id = %s::uuid)
          )
        ORDER BY d.document_id
        """,
        (list(NEWS_FEEDS), siren_id, siren_id),
    ).fetchall()
    updated = 0
    errors = []

    for document_id, title, body in articles:
        try:
            text = summarize_article(title, body)

            if not text:
                continue

            updated += connection.execute(
                """
                UPDATE public.source_document SET summary = %s, updated_at = now()
                WHERE document_id = %s AND title = %s AND body_text = %s
                  AND nullif(btrim(summary), '') IS NULL
                """,
                (text, document_id, title, body),
            ).rowcount
        except (OpenAIError, psycopg.Error, ValueError) as error:
            errors.append({"stage": "article_summary", "document_id": document_id, "error": type(error).__name__})

    return updated, errors
