"""재해조사보고서의 사고 사례와 근거 청크를 한 건씩 적재."""
from uuid import UUID

from pgvector import Vector
from psycopg.types.json import Jsonb

from app.db.moel.schema import check_database
from app.db.moel.source import (
    EMBEDDING_DIMENSIONS,
    get_content_date,
    mark_feed_success,
    upsert_attachment,
    upsert_document,
    upsert_feed,
    validate_document,
)


CASE_COLUMNS = {
    "content_id", "case_kind", "accident_date", "industry_name", "region_name",
    "accident_type_id", "business_size_text", "severity_text", "fatality_count",
    "fatality_count_min", "accident_summary", "causes", "prevention_measures",
}


def check_investigation_database(connection):
    check_database(connection)
    columns = connection.execute(
        """
        SELECT attname FROM pg_attribute
        WHERE attrelid = to_regclass('accident_cases') AND attnum > 0 AND NOT attisdropped
        """
    ).fetchall()
    missing = CASE_COLUMNS - {name for (name,) in columns}

    if missing:
        raise ValueError(f"accident_cases 필수 컬럼 누락: {', '.join(sorted(missing))}")

    if connection.execute("SELECT to_regclass('accident_types')").fetchone()[0] is None:
        raise ValueError("accident_types 테이블이 없습니다.")


def _upsert_content(cur, document_id, article):
    external_id = article["external_id"]
    cur.execute(
        "SELECT content_id FROM content_document WHERE document_id = %s AND item_key = %s",
        (document_id, external_id),
    )
    row = cur.fetchone()
    fields = (article["title"], get_content_date(article), (article["body_text"] or "")[:200])

    if row is not None:
        cur.execute(
            "UPDATE content SET title = %s, content_date = %s, preview = %s WHERE content_id = %s",
            (*fields, row[0]),
        )
        return row[0]

    cur.execute(
        "INSERT INTO content (content_type, title, content_date, preview) "
        "VALUES ('MOEL', %s, %s, %s) RETURNING content_id",
        fields,
    )
    content_id = cur.fetchone()[0]
    cur.execute(
        "INSERT INTO content_document (content_id, document_id, item_key) VALUES (%s, %s, %s)",
        (content_id, document_id, external_id),
    )
    return content_id


def _upsert_case(cur, content_id, case):
    cur.execute(
        """
        INSERT INTO accident_cases (
            content_id, case_kind, accident_date, industry_name, region_name, accident_type_id,
            business_size_text, severity_text, fatality_count, fatality_count_min,
            accident_summary, causes, prevention_measures
        ) VALUES (
            %s, 'INVESTIGATION_REPORT', %s, %s, %s, (SELECT id FROM accident_types WHERE name = %s),
            %s, %s, %s, %s, %s, %s, %s
        )
        ON CONFLICT (content_id) DO UPDATE SET
            accident_date = EXCLUDED.accident_date,
            industry_name = EXCLUDED.industry_name,
            region_name = EXCLUDED.region_name,
            accident_type_id = COALESCE(EXCLUDED.accident_type_id, accident_cases.accident_type_id),
            business_size_text = EXCLUDED.business_size_text,
            severity_text = EXCLUDED.severity_text,
            fatality_count = EXCLUDED.fatality_count,
            fatality_count_min = EXCLUDED.fatality_count_min,
            accident_summary = EXCLUDED.accident_summary,
            causes = EXCLUDED.causes,
            prevention_measures = EXCLUDED.prevention_measures
        WHERE accident_cases.case_kind = EXCLUDED.case_kind
        RETURNING content_id
        """,
        (content_id, case["accident_date"], case["industry"], case["region"],
         case["accident_type"], case["company_size"], case["severity"],
         case["fatality_count"], case["fatality_count_min"],
         case["accident_summary"], case["causes"], case["prevention_measures"]),
    )

    if cur.fetchone() is None:
        raise ValueError("다른 종류의 사고 사례를 덮어쓸 수 없습니다.")


def _save_chunk(cur, document_id, content_id, attachment_id, attachment, chunk):
    cur.execute(
        """
        INSERT INTO document_chunks AS saved (
            chunk_id, document_id, attachment_id, content_id, source_file_key, source_sha256,
            extraction_version, chunker_version, input_hash, chunk_index,
            page_start, page_end, chunk_text, embedding, is_current
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
        ON CONFLICT (chunk_id) DO UPDATE SET is_current = TRUE, input_hash = EXCLUDED.input_hash,
            source_file_key = COALESCE(EXCLUDED.source_file_key, saved.source_file_key)
        WHERE (saved.document_id, saved.attachment_id, saved.content_id, saved.source_sha256,
               saved.extraction_version, saved.chunker_version, saved.chunk_index,
               saved.page_start, saved.page_end, saved.chunk_text, saved.embedding)
              IS NOT DISTINCT FROM
              (EXCLUDED.document_id, EXCLUDED.attachment_id, EXCLUDED.content_id, EXCLUDED.source_sha256,
               EXCLUDED.extraction_version, EXCLUDED.chunker_version, EXCLUDED.chunk_index,
               EXCLUDED.page_start, EXCLUDED.page_end, EXCLUDED.chunk_text, EXCLUDED.embedding)
        RETURNING chunk_id
        """,
        (UUID(chunk["chunk_id"]), document_id, attachment_id, content_id, attachment.get("storage_key"),
         attachment["sha256"],
         attachment["extraction_version"], chunk["chunk_version"], chunk["input_hash"],
         chunk["chunk_index"], chunk["page_start"], chunk["page_end"], chunk["text"],
         Vector(chunk["embedding"])),
    )

    if cur.fetchone() is None:
        raise ValueError("같은 청크 ID의 원문·페이지·벡터 또는 연결 정보가 다릅니다.")


def save_investigation(feed, article, attachments, case, connection):
    validate_document(feed, article, attachments, board="investigation")

    if not attachments or any(not item.get("chunks") for item in attachments):
        raise ValueError("모든 조사보고서 첨부에 검증된 청크가 필요합니다.")

    models = {item["embedding_model"] for item in attachments}

    if len(models) != 1:
        raise ValueError("한 보고서에 여러 임베딩 모델이 섞였습니다.")

    model = models.pop()
    chunk_count = 0

    with connection.transaction(), connection.cursor() as cur:
        feed_id = upsert_feed(cur, feed)
        document_id = upsert_document(cur, feed_id, article)

        cur.execute(
            """
            UPDATE source_document SET metadata = metadata || %s
            WHERE document_id = %s AND (metadata->>'embedding_model' IS NULL OR metadata->>'embedding_model' = %s)
            RETURNING document_id
            """,
            (Jsonb({"embedding_model": model, "embedding_dimensions": EMBEDDING_DIMENSIONS}), document_id, model),
        )

        if cur.fetchone() is None:
            raise ValueError("다른 임베딩 모델을 쓰는 보고서를 덮어쓸 수 없습니다.")

        content_id = _upsert_content(cur, document_id, article)
        _upsert_case(cur, content_id, case)

        cur.execute(
            "UPDATE document_chunks SET is_current = FALSE WHERE document_id = %s AND is_current",
            (document_id,),
        )
        cur.execute(
            """
            UPDATE document_attachment SET processing_status = 'skipped'
            WHERE document_id = %s AND external_file_key <> ALL(%s::text[])
            """,
            (document_id, [item["external_file_key"] for item in attachments]),
        )

        for attachment in attachments:
            cur.execute(
                """
                SELECT storage_key, sha256 FROM document_attachment
                WHERE document_id = %s AND external_file_key = %s
                """,
                (document_id, attachment["external_file_key"]),
            )
            original = cur.fetchone()

            if original and original[0] is not None and original[1] != attachment["sha256"]:
                raise ValueError("보관된 원본과 다른 PDF로 첨부를 덮어쓸 수 없습니다.")

            if original and original[0] is not None and attachment.get("storage_key") is None:
                attachment = {**attachment, "storage_key": original[0]}

            attachment_id = upsert_attachment(cur, document_id, content_id, attachment)

            for chunk in attachment["chunks"]:
                _save_chunk(cur, document_id, content_id, attachment_id, attachment, chunk)
                chunk_count += 1

            cur.execute(
                """
                UPDATE document_attachment SET processing_status = 'processed'
                WHERE attachment_id = %s
                """,
                (attachment_id,),
            )

        cur.execute(
            """
            UPDATE source_document SET processing_status = 'processed'
            WHERE document_id = %s
            """,
            (document_id,),
        )
        mark_feed_success(cur, feed_id, document_id)

    return {"document_id": document_id, "content_id": content_id, "chunk_count": chunk_count}
