"""입법·행정예고 상세 적재"""
from datetime import date


def upsert_legal_notice(cur, content_id, article):
    metadata = article["metadata"]
    deadline = metadata["opinion_deadline"]

    cur.execute(
        """
        INSERT INTO legal_notices (content_id, notice_kind, notice_number, announced_on, opinion_end_date)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (content_id) DO UPDATE SET
            notice_kind = EXCLUDED.notice_kind, notice_number = EXCLUDED.notice_number,
            announced_on = EXCLUDED.announced_on, opinion_end_date = EXCLUDED.opinion_end_date
        """,
        (content_id, metadata["notice_kind"], metadata["notice_number"], article["published_date"],
         date.fromisoformat(deadline) if deadline else None),
    )
