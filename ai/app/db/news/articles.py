"""뉴스 원문과 콘텐츠를 같은 기사 주소 기준으로 저장합니다."""
import hashlib
from datetime import datetime, time

from app.collectors.news.client import NEWS_API_URL
from app.collectors.news.web import WEB_NEWS_FEED, WEB_SEARCH_URL
from app.news.siren import SEOUL, article_identity, legacy_article_urls


NEWS_FEEDS = {
    "NAVER_NEWS": ("NAVER", "네이버 뉴스 검색", NEWS_API_URL),
    WEB_NEWS_FEED: ("OPENAI", "외부 웹 뉴스 검색", WEB_SEARCH_URL),
}


def lock_articles(connection):
    """두 수집 경로의 기사 중복 검사와 쓰기를 직렬화합니다."""
    connection.execute("SELECT pg_advisory_xact_lock(hashtextextended('sirens.news.articles', 0))")


def article_external_ids(url, *, stored_url=None):
    """현재 기사 식별자와 예전 URL 해시를 같은 순서로 돌려줍니다."""
    identity = article_identity(url)
    legacy_urls = sorted(legacy_article_urls(stored_url or url))
    return [hashlib.sha256(value.encode()).hexdigest() for value in (identity, *legacy_urls)]


def store_article(connection, article, *, stored_url=None):
    """기사 원문과 NEWS 콘텐츠를 찾아 재사용하거나 함께 생성합니다."""
    url = article["url"]
    stored_url = stored_url or url
    feed_id = None
    external_ids = article_external_ids(url, stored_url=stored_url)
    external_id = external_ids[0]
    title = article["title"]
    body = article.get("body_text")
    publication = article.get("original_publication")
    published_date = publication.date() if isinstance(publication, datetime) else publication
    published_time = publication.time() if isinstance(publication, datetime) else None
    content_date = article.get("published_at")

    if published_date is not None:
        # 날짜만 공개한 기사는 원문 시각을 비워두고 목록 정렬에만 자정을 사용합니다.
        content_date = datetime.combine(published_date, published_time or time.min, tzinfo=SEOUL)

    document = connection.execute(
        """
        SELECT d.document_id, d.published_date
        FROM public.source_document d JOIN public.source_feed f USING (feed_id)
        WHERE f.code = ANY(%s) AND d.external_id = ANY(%s)
          AND d.document_kind = 'NEWS_ARTICLE'
        ORDER BY (d.source_url = %s) DESC, d.document_id LIMIT 1
        """,
        (list(NEWS_FEEDS), external_ids, stored_url),
    ).fetchone()

    fill_publication = published_date is not None and document is not None and document[1] is None

    if document:
        document_id = document[0]

        if body or fill_publication:
            connection.execute(
                """
                UPDATE public.source_document
                SET body_text = CASE WHEN nullif(btrim(body_text), '') IS NULL
                                     THEN COALESCE(%s, body_text) ELSE body_text END,
                    published_time = CASE WHEN published_date IS NULL THEN %s ELSE published_time END,
                    published_date = COALESCE(published_date, %s),
                    updated_at = now()
                WHERE document_id = %s
                  AND ((%s::text IS NOT NULL AND nullif(btrim(body_text), '') IS NULL)
                       OR (%s::date IS NOT NULL AND published_date IS NULL))
                """,
                (body, published_time, published_date, document_id, body, published_date),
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
                (feed_id, external_id, source_url, title, body_text, published_date, published_time,
                 document_kind, processing_status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'NEWS_ARTICLE', 'processed')
            ON CONFLICT (feed_id, external_id) DO UPDATE SET
                body_text = CASE WHEN nullif(btrim(source_document.body_text), '') IS NULL
                                 THEN EXCLUDED.body_text ELSE source_document.body_text END,
                published_time = CASE WHEN source_document.published_date IS NULL
                                      THEN EXCLUDED.published_time ELSE source_document.published_time END,
                published_date = COALESCE(source_document.published_date, EXCLUDED.published_date),
                updated_at = now()
            RETURNING document_id
            """,
            (feed_id, external_id, url, title, body, published_date, published_time),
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
            VALUES ('NEWS', %s, COALESCE(%s, now())) RETURNING content_id
            """,
            (title[:500], content_date),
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

        if fill_publication:
            connection.execute(
                "UPDATE public.content SET content_date = %s WHERE content_id = %s AND content_type = 'NEWS'",
                (content_date, news_id),
            )

    if feed_id is not None:
        connection.execute(
            "UPDATE public.source_feed SET last_success_at = now() WHERE feed_id = %s",
            (feed_id,),
        )

    return news_id, document_id
