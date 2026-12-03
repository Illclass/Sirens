"""적재가 끝난 사이렌의 직접 인용 조문과 예방 참고 조문을 연결합니다."""
import os
from collections import defaultdict
from contextlib import nullcontext

import psycopg
from dotenv import load_dotenv
from openai import OpenAIError
from psycopg.rows import dict_row

from app.agents.law_tools import find_applicable_articles
from app.agents.llm import DEFAULT_MODEL, make_client
from app.paths import ENV_FILE
from app.reports.daily.evidence import load_routing
from app.reports.daily.law_references import law_mentions, read_articles, read_siren_law_links


BATCH_SIZE = 100
MAX_ATTEMPTS = 3


def applicable_picker(client, model=DEFAULT_MODEL):
    """사고 내용에 직접 적용되는 사업주 의무 조문을 고르는 함수를 만듭니다(NFR-01 05 적용 조문 평가와 같은 방식)."""

    def pick(connection, row, limit):
        rows = find_applicable_articles(connection, row["description"], client=client, model=model,
                                        as_of=row["reference_date"], top_k=limit)
        return [(item["law_name"], item["article_number"]) for item in rows]

    return pick


def update_law_links(cur, row, mentions, references, limit, summary):
    """기존 연결을 보존하고 대기열에서 만든 조문만 새 순위에 맞게 교체합니다."""
    managed = set(row["managed_article_ids"])
    cur.execute(
        "SELECT law_article_id FROM public.content_law_article WHERE content_id = %s",
        (row["content_id"],),
    )
    preserved = {item["law_article_id"] for item in cur.fetchall()} - managed
    slots = max(0, limit - len(preserved))
    selected = {}
    retry = False

    for key, basis in mentions:
        if key not in references:
            retry = retry or slots > 0
            continue

        article_id = references[key]["law_article_id"]

        if article_id in preserved:
            selected[article_id] = basis
        elif slots:
            selected[article_id] = basis
            slots -= 1

    stale = managed - selected.keys()

    if stale:
        cur.execute(
            "DELETE FROM public.content_law_article WHERE content_id = %s AND law_article_id = ANY(%s::uuid[])",
            (row["content_id"], sorted(stale)),
        )
        managed.difference_update(stale)

    for article_id, basis in selected.items():
        cur.execute(
            """
            INSERT INTO public.content_law_article (content_id, law_article_id, relation_basis)
            VALUES (%s, %s, %s)
            ON CONFLICT (content_id, law_article_id) DO NOTHING
            RETURNING relation_basis
            """,
            (row["content_id"], article_id, basis),
        )
        changed = cur.fetchone()

        if changed is not None:
            managed.add(article_id)
        else:
            cur.execute(
                """
                UPDATE public.content_law_article
                SET relation_basis = %s
                WHERE content_id = %s AND law_article_id = %s
                  AND (relation_basis IS NULL OR (relation_basis = 'related_work' AND %s = 'source_citation'))
                RETURNING relation_basis
                """,
                (basis, row["content_id"], article_id, basis),
            )
            changed = cur.fetchone()

        if changed is not None:
            summary[changed["relation_basis"]] += 1

    return retry, sorted(managed)


def queue_missing_law_links(cur, limit):
    """연결이 없거나 한도보다 적은 기존 사이렌을 등록합니다."""
    cur.execute(
        """
        INSERT INTO public.siren_law_link_queue (siren_id)
        SELECT s.id FROM public.sirens s
        WHERE s.content_id IS NOT NULL
          AND (SELECT count(*) FROM public.content_law_article l WHERE l.content_id = s.content_id) < %s
        ON CONFLICT (siren_id) DO NOTHING
        """,
        (limit,),
    )
    return cur.rowcount


def queue_relink(cur, limit=None):
    """이미 연결된 사이렌을 다시 연결하도록 등록합니다.

    작업 기준(related_work) 조문을 교체 대상(managed_article_ids)으로 넘기고, 원문 인용(source_citation) 조문은 그대로 둡니다.
    새로 고른 조문과 같은 조문은 남고, 고르지 않은 조문만 지워집니다.
    """
    cur.execute(
        """
        INSERT INTO public.siren_law_link_queue (siren_id, managed_article_ids)
        SELECT s.id, ARRAY(SELECT l.law_article_id FROM public.content_law_article l
                           WHERE l.content_id = s.content_id AND l.relation_basis = 'related_work'
                           ORDER BY l.law_article_id)
        FROM public.sirens s
        WHERE s.content_id IS NOT NULL
        ORDER BY s.id
        LIMIT %s
        ON CONFLICT (siren_id) DO UPDATE
        SET managed_article_ids = ARRAY(SELECT DISTINCT unnest(siren_law_link_queue.managed_article_ids
                                                                || EXCLUDED.managed_article_ids)),
            attempts = 0, next_attempt_at = now()
        RETURNING (SELECT content_id FROM public.sirens WHERE id = siren_id) AS content_id
        """,
        (limit,),
    )
    return [row["content_id"] for row in cur.fetchall()]


def relink_law_links(connection, *, pick, apply=False, limit=None):
    """기존 사이렌의 조문 연결을 현재 방식(원문 인용 → 적용 조문 → 작업 규칙)으로 다시 만듭니다.

    apply=False면 같은 처리를 한 트랜잭션 안에서 해 보고 되돌려, 바뀌는 조문만 보여 줍니다(DB 변경 없음).
    apply=True면 대기열 등록을 먼저 확정하고 100건씩 따로 반영합니다. 중간에 멈추면 남은 대기열은 다음 사이렌 배치가 이어서 처리합니다.
    출력: 요약(등록·변경·유지 건수와 바뀐 조문 목록)
    """
    policy = load_routing()["law_reference_policy"]
    policy["topics"].extend(policy["siren_topics"])
    summary = {"status": "success", "mode": "apply" if apply else "dry_run", "completed": 0, "deferred": 0,
               "exhausted": 0, "source_citation": 0, "related_work": 0, "applicable": 0, "applicable_failed": 0}

    # 확인 실행은 전체를 한 트랜잭션으로 묶어 되돌리고, 반영은 등록과 100건 단위가 각각 확정됩니다.
    with nullcontext() if apply else connection.transaction(force_rollback=True):
        with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
            if not law_link_schema_ready(cur):
                return {**summary, "status": "schema_missing", "migration": "app/db/sirens/law_links.sql"}

            content_ids = queue_relink(cur, limit)
            before = read_siren_law_links(cur, content_ids)

        summary["queued"] = len(content_ids)

        while process_law_link_batch(connection, policy, summary, pick):
            pass

        with connection.cursor(row_factory=dict_row) as cur:
            after = read_siren_law_links(cur, content_ids)

    changes = []

    for content_id in content_ids:
        old, new = list(before.get(content_id, {})), list(after.get(content_id, {}))

        if set(old) != set(new):
            changes.append({"content_id": content_id, "before": [" ".join(key) for key in old],
                            "after": [" ".join(key) for key in new]})

    return {**summary, "changed": len(changes), "unchanged": len(content_ids) - len(changes), "changes": changes}


def process_pending_law_links(connection=None, *, backfill=False, pick=None):
    """사이렌 적재와 별도 트랜잭션에서 대기 중인 조문 연결을 처리합니다.

    pick: 사고 내용으로 적용 조문을 고르는 함수(applicable_picker). 없으면 게시글 인용·작업 단서 규칙으로만 연결합니다.
    배치 실행(connection 없이 호출)에서는 OPENAI_API_KEY가 있으면 자동으로 만듭니다.
    """
    if connection is None:
        load_dotenv(ENV_FILE)
        database_url = os.getenv("DATABASE_URL")

        if not database_url:
            raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

        if pick is None and os.getenv("OPENAI_API_KEY"):
            with make_client(DEFAULT_MODEL) as client:
                return process_pending_law_links(backfill=backfill, pick=applicable_picker(client))

        with psycopg.connect(database_url, connect_timeout=5, autocommit=True) as active:
            return process_pending_law_links(active, backfill=backfill, pick=pick)

    summary = {"status": "success", "completed": 0, "deferred": 0, "exhausted": 0,
               "source_citation": 0, "related_work": 0, "applicable": 0, "applicable_failed": 0}
    policy = load_routing()["law_reference_policy"]
    policy["topics"].extend(policy["siren_topics"])

    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        if not law_link_schema_ready(cur):
            return {**summary, "status": "schema_missing", "migration": "app/db/sirens/law_links.sql"}

        if backfill:
            summary["queued"] = queue_missing_law_links(cur, policy["max_items"])

    while process_law_link_batch(connection, policy, summary, pick) and backfill:
        pass

    return summary


def law_link_schema_ready(cur):
    cur.execute(
        """
        SELECT (SELECT count(*) = 2 FROM pg_attribute
                WHERE attrelid = to_regclass('public.siren_law_link_queue')
                  AND attname IN ('attempts', 'managed_article_ids') AND NOT attisdropped)
           AND EXISTS (SELECT FROM pg_attribute
                       WHERE attrelid = to_regclass('public.content_law_article')
                         AND attname = 'relation_basis' AND NOT attisdropped)
           AND EXISTS (SELECT FROM pg_trigger
                       WHERE tgrelid = to_regclass('public.sirens')
                         AND tgname = 'queue_siren_law_links' AND tgenabled IN ('O', 'A')) AS ready
        """
    )
    return cur.fetchone()["ready"]


def process_law_link_batch(connection, policy, summary, pick=None):
    fallback_policy = {"names": {}, "topics": policy["siren_fallback_topics"]}

    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT q.siren_id, q.reference_date, q.attempts, q.managed_article_ids,
                   s.content_id, s.title, s.description, s.prevention_measures, t.name AS accident_type,
                   NOT EXISTS (SELECT FROM public.content_law_article l WHERE l.content_id = s.content_id) AS unlinked,
                   d.body_text,
                   ARRAY(
                       SELECT c.chunk_text FROM public.document_chunks c
                       JOIN public.source_document sd USING (document_id)
                       JOIN public.source_feed f USING (feed_id)
                       WHERE c.content_id = s.content_id AND c.is_current AND f.code = 'KOSHA_SIRENS'
                       ORDER BY c.chunk_index, c.chunk_id
                   ) AS chunks,
                   ARRAY(
                       SELECT DISTINCT a.extracted_text
                       FROM public.content_attachment ca
                       JOIN public.document_attachment a USING (attachment_id)
                       JOIN public.source_document sd USING (document_id)
                       JOIN public.source_feed f USING (feed_id)
                       WHERE ca.content_id = s.content_id AND f.code = 'KOSHA_SIRENS'
                         AND a.extracted_text IS NOT NULL
                       ORDER BY a.extracted_text
                   ) AS attachment_texts
            FROM public.siren_law_link_queue q
            JOIN public.sirens s ON s.id = q.siren_id
            LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
            LEFT JOIN LATERAL (
                SELECT sd.document_id, sd.body_text
                FROM public.content_document cd
                JOIN public.source_document sd USING (document_id)
                JOIN public.source_feed f USING (feed_id)
                WHERE cd.content_id = s.content_id AND f.code = 'KOSHA_SIRENS'
                ORDER BY (sd.document_kind = 'SIREN_POST') DESC, sd.document_id
                LIMIT 1
            ) d ON true
            WHERE q.next_attempt_at <= now() AND s.content_id IS NOT NULL
            ORDER BY q.attempts, q.next_attempt_at, q.siren_id
            LIMIT %s
            FOR UPDATE OF q SKIP LOCKED
            """,
            (BATCH_SIZE,),
        )
        sources = defaultdict(list)

        rows = cur.fetchall()

        for row in rows:
            chunks = [{"chunk_text": text} for text in (*row["chunks"], *row["attachment_texts"])]
            mentions = law_mentions(row, chunks, policy)

            # 게시글이 직접 인용한 조문을 먼저 두고, 사고 내용에 적용되는 의무 조문을 그다음, 작업 단서 규칙 조문을 마지막에 둡니다.
            # 모델 호출이 실패하면 규칙 연결만 씁니다.
            if pick and row.get("description"):
                try:
                    chosen = pick(connection, row, policy["max_items"])
                except (OpenAIError, ValueError):
                    summary["applicable_failed"] += 1
                else:
                    summary["applicable"] += 1
                    cited = {key: basis for key, basis in mentions.items() if basis == "source_citation"}
                    mentions = {**cited, **{key: "related_work" for key in chosen if key not in cited},
                                **{key: basis for key, basis in mentions.items() if key not in cited}}

            if not mentions and row["unlinked"]:
                mentions = law_mentions(row, chunks, fallback_policy)

            sources[row["reference_date"]].append((row, list(mentions.items())))

        for day, articles in sources.items():
            references = read_articles(cur, {key for _, mentions in articles for key, _ in mentions}, day)

            for row, mentions in articles:
                retry, managed = update_law_links(cur, row, mentions, references, policy["max_items"], summary)
                attempts = row["attempts"] + 1

                # 시행본이 아직 없는 조문은 다음날 다시 확인하고, 상한에 도달하면 대기열에서 제외합니다.
                if retry and attempts < MAX_ATTEMPTS:
                    cur.execute(
                        """
                        UPDATE public.siren_law_link_queue
                        SET next_attempt_at = now() + interval '1 day', attempts = %s, managed_article_ids = %s
                        WHERE siren_id = %s
                        """,
                        (attempts, managed, row["siren_id"]),
                    )
                    summary["deferred"] += 1
                else:
                    cur.execute("DELETE FROM public.siren_law_link_queue WHERE siren_id = %s", (row["siren_id"],))
                    summary["exhausted" if retry else "completed"] += 1

    return len(rows) == BATCH_SIZE
