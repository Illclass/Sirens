"""적재가 끝난 사이렌의 직접 인용 조문과 예방 참고 조문을 연결합니다."""
import os
from collections import defaultdict

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.paths import ENV_FILE
from app.reports.evidence import load_routing
from app.reports.law_references import law_mentions, read_articles


BATCH_SIZE = 100


def process_pending_law_links(connection=None):
    """사이렌 적재와 별도 트랜잭션에서 대기 중인 조문 연결을 처리합니다."""
    if connection is None:
        load_dotenv(ENV_FILE)
        database_url = os.getenv("DATABASE_URL")

        if not database_url:
            raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

        with psycopg.connect(database_url, connect_timeout=5, autocommit=True) as active:
            return process_pending_law_links(active)

    summary = {"status": "success", "completed": 0, "deferred": 0, "source_citation": 0, "related_work": 0}
    policy = load_routing()["law_reference_policy"]

    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT to_regclass('public.siren_law_link_queue') AS queue")

        if cur.fetchone()["queue"] is None:
            return {**summary, "status": "schema_missing", "migration": "app/db/sirens/law_links.sql"}

        cur.execute(
            """
            SELECT q.siren_id, q.reference_date, s.content_id, s.title, s.description, s.prevention_measures,
                   d.body_text,
                   ARRAY(
                       SELECT c.chunk_text FROM public.document_chunks c
                       WHERE c.document_id = d.document_id AND c.is_current
                         AND (c.content_id = s.content_id OR c.content_id IS NULL)
                       ORDER BY c.chunk_index, c.chunk_id
                   ) AS chunks
            FROM public.siren_law_link_queue q
            JOIN public.sirens s ON s.id = q.siren_id
            LEFT JOIN LATERAL (
                SELECT sd.document_id, sd.body_text
                FROM public.content_document cd
                JOIN public.source_document sd USING (document_id)
                JOIN public.source_feed f USING (feed_id)
                WHERE cd.content_id = s.content_id AND f.code = 'KOSHA_SIRENS'
                ORDER BY (sd.document_kind = 'SIREN_POST') DESC, sd.document_id
                LIMIT 1
            ) d ON true
            WHERE q.next_attempt_at <= now()
            ORDER BY q.next_attempt_at, q.siren_id
            LIMIT %s
            FOR UPDATE OF q SKIP LOCKED
            """,
            (BATCH_SIZE,),
        )
        sources = defaultdict(list)

        for row in cur.fetchall():
            chunks = [{"chunk_text": text} for text in row["chunks"]]
            mentions = list(law_mentions(row, chunks, policy).items())[:policy["max_items"]]
            sources[row["reference_date"]].append((row, mentions))

        for day, articles in sources.items():
            references = read_articles(cur, {key for _, mentions in articles for key, _ in mentions}, day)

            for row, mentions in articles:
                for key, basis in mentions:
                    if key not in references:
                        continue

                    cur.execute(
                        """
                        INSERT INTO public.content_law_article AS existing (content_id, law_article_id, relation_basis)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (content_id, law_article_id) DO UPDATE
                        SET relation_basis = EXCLUDED.relation_basis
                        WHERE existing.relation_basis IS NULL
                           OR (existing.relation_basis = 'related_work' AND EXCLUDED.relation_basis = 'source_citation')
                        RETURNING relation_basis
                        """,
                        (row["content_id"], references[key]["law_article_id"], basis),
                    )
                    changed = cur.fetchone()

                    if changed is not None:
                        summary[changed["relation_basis"]] += 1

                # 시행본이나 청크가 아직 적재되지 않은 조문은 다음날 다시 확인합니다.
                if any(key not in references for key, _ in mentions):
                    cur.execute(
                        "UPDATE public.siren_law_link_queue SET next_attempt_at = now() + interval '1 day' WHERE siren_id = %s",
                        (row["siren_id"],),
                    )
                    summary["deferred"] += 1
                else:
                    cur.execute("DELETE FROM public.siren_law_link_queue WHERE siren_id = %s", (row["siren_id"],))
                    summary["completed"] += 1

    return summary
