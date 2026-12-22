"""신규 사이렌의 뉴스 검색 대기열과 기사 연결을 저장합니다."""
import os

import psycopg
from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

from app.db.news.articles import NEWS_FEEDS, lock_articles, store_article
from app.db.news.standalone import find_standalone_article
from app.news.article_kinds import choose_representative
from app.news.pipeline import VERIFIED_RELATIONS, search_and_verify_news
from app.news.siren import article_identity
from app.news.summary import summarize_article
from app.paths import ENV_FILE


SUMMARY_BATCH_SIZE = 50
SUMMARY_LOCK_KEY = "sirens.news.summaries"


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
        representative = choose_representative({url: verified[url] for url in candidates},
                                               {url: article.get("title") for url, article in candidates.items()})

    # 두 검색 출처에서 같은 기사를 동시에 찾을 수 있습니다.
    lock_articles(connection)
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
    news_id, _ = store_article(connection, article, stored_url=stored_urls.get(article_identity(representative)))
    return link_representative(connection, content_id, news_id)


def link_representative(connection, content_id, news_id):
    """이미 적재한 뉴스 콘텐츠를 사고의 대표 기사에 연결합니다."""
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

                    has_representative = any(kind in VERIFIED_RELATIONS for _, _, kind, _ in previous)
                    stored_id = None if has_representative else find_standalone_article(connection, accident)
                    result = search_and_verify_news(accident, previous) if stored_id is None else {
                        "articles": [], "verified": {}, "outcome": "verified", "naver_attempts": 0,
                        "external_searched": False, "limited": False, "errors": [],
                    }
                    articles = result["articles"]
                    verified = result["verified"]
                    # 사고 경위를 다룬 기사를 경영·주가 기사보다 먼저 대표 기사로 고릅니다.
                    representative = choose_representative(
                        verified, {article["url"]: article.get("title") for article in articles})

                    if not has_representative:
                        lock_articles(connection)
                        stored_id = stored_id or find_standalone_article(connection, accident)

                    if stored_id is not None:
                        linked = link_representative(connection, content_id, stored_id)
                    else:
                        linked = link_articles(
                            connection, content_id, articles, verified=verified, representative=representative,
                        )

                    outcome = "verified" if stored_id is not None else result["outcome"]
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
                summary["verified"] += 1 if stored_id is not None else len(verified)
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
        except (OpenAIError, psycopg.Error) as error:
            summary["errors"].append({"stage": "article_summary", "error": type(error).__name__})

    if summary["errors"]:
        summary["status"] = "partial"

    return summary


def fill_missing_article_summaries(connection, *, siren_id=None):
    """검증 후 연결된 기사에 저장된 본문으로 화면용 요약을 채웁니다."""
    locked = connection.execute(
        "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))", (SUMMARY_LOCK_KEY,),
    ).fetchone()[0]

    if not locked:
        return 0, []

    # 기사별 저장을 바로 확정하고, 실행 중인 배치에서만 모델을 호출합니다.
    try:
        return summarize_pending_articles(connection, siren_id)
    finally:
        connection.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (SUMMARY_LOCK_KEY,))


def summarize_pending_articles(connection, siren_id):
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
        ORDER BY d.metadata->>'article_summary_failed_at' NULLS FIRST, d.document_id
        LIMIT %s
        """,
        (list(NEWS_FEEDS), siren_id, siren_id, SUMMARY_BATCH_SIZE),
    ).fetchall()
    updated = 0
    errors = []

    if not articles:
        return updated, errors

    with OpenAI(timeout=20, max_retries=1) as client:
        for document_id, title, body in articles:
            try:
                text = summarize_article(title, body, client=client)

                if not text:
                    raise ValueError("기사 요약이 비어 있습니다.")

                updated += connection.execute(
                    """
                    UPDATE public.source_document
                    SET summary = %s, metadata = metadata - 'article_summary_failed_at', updated_at = now()
                    WHERE document_id = %s AND title = %s AND body_text = %s
                      AND nullif(btrim(summary), '') IS NULL
                    """,
                    (text, document_id, title, body),
                ).rowcount
            except (OpenAIError, ValueError) as error:
                errors.append({"stage": "article_summary", "document_id": document_id, "error": type(error).__name__})
                # 반복 실패한 기사가 다음 배치의 새 기사 처리를 막지 않도록 순서를 뒤로 보냅니다.
                connection.execute(
                    """
                    UPDATE public.source_document
                    SET metadata = metadata || jsonb_build_object('article_summary_failed_at', now() AT TIME ZONE 'UTC')
                    WHERE document_id = %s AND title = %s AND body_text = %s
                      AND nullif(btrim(summary), '') IS NULL
                    """,
                    (document_id, title, body),
                )
            except psycopg.Error as error:
                errors.append({"stage": "article_summary", "document_id": document_id, "error": type(error).__name__})

    return updated, errors
