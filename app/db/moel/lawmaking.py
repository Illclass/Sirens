"""입법·행정예고 상세 적재"""
from datetime import date


def upsert_legal_notice(cur, content_id, article):
    metadata = article["metadata"]
    deadline = metadata["opinion_deadline"]

    cur.execute(
        """
        INSERT INTO legal_notices (
            content_id, notice_kind, notice_number, announced_on, opinion_end_date, purpose, major_changes,
            opinion_submission_url, opinion_submission_email, opinion_submission_address
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (content_id) DO UPDATE SET
            notice_kind = EXCLUDED.notice_kind, notice_number = EXCLUDED.notice_number,
            announced_on = EXCLUDED.announced_on, opinion_end_date = EXCLUDED.opinion_end_date,
            purpose = COALESCE(EXCLUDED.purpose, legal_notices.purpose),
            major_changes = COALESCE(EXCLUDED.major_changes, legal_notices.major_changes),
            opinion_submission_url = COALESCE(EXCLUDED.opinion_submission_url, legal_notices.opinion_submission_url),
            opinion_submission_email = COALESCE(EXCLUDED.opinion_submission_email, legal_notices.opinion_submission_email),
            opinion_submission_address = COALESCE(EXCLUDED.opinion_submission_address, legal_notices.opinion_submission_address)
        """,
        (content_id, metadata["notice_kind"], metadata["notice_number"], article["published_date"],
         date.fromisoformat(deadline) if deadline else None, article.get("purpose"), article.get("major_changes"),
         article.get("opinion_submission_url"), article.get("opinion_submission_email"),
         article.get("opinion_submission_address")),
    )


def completed_versions(connection, keys, *, feed_code):
    if not keys:
        return {}

    return dict(connection.execute(
        """
        SELECT d.external_id, d.metadata->>'pipeline_version'
        FROM source_document d JOIN source_feed f USING (feed_id)
        JOIN content_document cd ON cd.document_id = d.document_id AND cd.item_key = d.external_id
        JOIN legal_notices n USING (content_id)
        WHERE f.code = %s AND d.processing_status = 'processed' AND d.external_id = ANY(%s::text[])
        """,
        (feed_code, keys),
    ).fetchall())
