"""입법·행정예고 상세 적재"""
from datetime import date


def upsert_legal_notice(cur, document_id, content_id, article, attachments):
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

    # 개정 공고에서 빠진 첨부는 이력으로 남기고 현재 검색에서 제외
    cur.execute(
        """
        UPDATE document_attachment SET processing_status = 'skipped'
        WHERE document_id = %s AND external_file_key <> ALL(%s::text[])
        RETURNING attachment_id
        """,
        (document_id, [item["external_file_key"] for item in attachments]),
    )
    removed = [row[0] for row in cur.fetchall()]

    if removed:
        cur.execute(
            "UPDATE document_chunks SET is_current = FALSE WHERE attachment_id = ANY(%s) AND is_current",
            (removed,),
        )
