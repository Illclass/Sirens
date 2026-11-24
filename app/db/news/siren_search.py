"""신규 사이렌의 뉴스 검색 대기열과 기사 연결을 저장합니다."""
import hashlib
import os

import psycopg
from dotenv import load_dotenv

from app.collectors.news.client import NEWS_API_URL
from app.news.siren import find_siren_news
from app.news.verification import verified_articles
from app.paths import ENV_FILE


def link_articles(connection, content_id, articles, *, verified=None, representative=None):
    if not articles:
        return 0

    feed_id = connection.execute(
        """
        INSERT INTO public.source_feed (code, organization, name, dataset_type, list_url)
        VALUES ('NAVER_NEWS', 'NAVER', '네이버 뉴스 검색', 'NEWS', %s)
        ON CONFLICT (code) DO UPDATE SET updated_at = now()
        RETURNING feed_id
        """,
        (NEWS_API_URL,),
    ).fetchone()[0]
    linked = 0
    verified = verified or {}

    for article in sorted(articles, key=lambda article: article["url"]):
        external_id = hashlib.sha256(article["url"].encode()).hexdigest()
        title = article["title"]
        # 이 문서를 잠가 같은 URL의 콘텐츠가 동시에 생기지 않게 합니다.
        document_id = connection.execute(
            """
            INSERT INTO public.source_document
                (feed_id, external_id, source_url, title, document_kind, processing_status)
            VALUES (%s, %s, %s, %s, 'NEWS_ARTICLE', 'processed')
            ON CONFLICT (feed_id, external_id) DO UPDATE SET updated_at = now()
            RETURNING document_id
            """,
            (feed_id, external_id, article["url"], title),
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

    connection.execute(
        "UPDATE public.source_feed SET last_success_at = now() WHERE feed_id = %s", (feed_id,)
    )
    return linked


def process_pending_news(*, siren_id=None):
    """조회 실패는 다음 실행에서 재시도하고, 검색과 적재는 사이렌 커밋 이후 수행합니다."""
    load_dotenv(ENV_FILE)
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

    summary = {
        "status": "success", "searched": 0, "linked": 0, "verified": 0,
        "awaiting_review": 0, "skipped": 0, "limited": 0, "errors": [],
    }
    with psycopg.connect(database_url, connect_timeout=5, autocommit=True) as connection:
        if connection.execute("SELECT to_regclass('public.siren_news_search')").fetchone()[0] is None:
            return {**summary, "status": "schema_missing"}

        pending = connection.execute(
            """
            SELECT siren_id FROM public.siren_news_search
            WHERE finished_at IS NULL AND (%s::uuid IS NULL OR siren_id = %s::uuid)
            ORDER BY queued_at, siren_id
            """,
            (siren_id, siren_id),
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
                        WHERE job.siren_id = %s AND job.finished_at IS NULL
                        FOR UPDATE OF job SKIP LOCKED
                        """,
                        (siren_id,),
                    ).fetchone()
                    if row is None:
                        continue
                    content_id, day, clock, region, cause, description, accident_type = row
                    accident = {
                        "accident_date": day, "accident_time": clock, "region": region, "cause_object": cause,
                        "description": description, "accident_type": accident_type,
                    }
                    result = find_siren_news(accident) if day else {
                        "status": "insufficient_details", "articles": [], "queries": [],
                    }
                    status = result["status"]
                    articles = result["articles"]
                    verified = verified_articles(accident, articles)
                    representative = (
                        max(sorted(verified), key=verified.get, default=None) if status != "error" else None
                    )
                    linked = link_articles(connection, content_id, articles, verified=verified,
                                           representative=representative)
                    connection.execute(
                        """
                        UPDATE public.siren_news_search
                        SET attempts = attempts + 1, outcome = %s,
                            finished_at = CASE WHEN %s = 'error' THEN NULL ELSE now() END
                        WHERE siren_id = %s
                        """,
                        (status, status, siren_id),
                    )
                summary["linked"] += linked
                summary["verified"] += len(verified)
                summary["awaiting_review"] += len(articles) - len(verified)
                if status == "error":
                    summary["errors"].append({
                        "siren_id": str(siren_id),
                        "queries": [row for row in result["queries"] if row["status"] == "error"],
                    })
                elif status == "insufficient_details":
                    summary["skipped"] += 1
                else:
                    summary["searched"] += 1
                    summary["limited"] += status == "page_limit"
            except psycopg.Error as error:
                summary["errors"].append({"siren_id": str(siren_id), "error": type(error).__name__})

    if summary["errors"]:
        summary["status"] = "partial"
    return summary
