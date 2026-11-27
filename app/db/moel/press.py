"""고용노동부 원문·첨부파일·청크를 게시물 단위로 적재"""
import json
from pathlib import Path
from uuid import UUID, uuid5

from psycopg.types.json import Jsonb

from app.db.moel.source import (
    EMBEDDING_DIMENSIONS, get_connection, get_content_date, mark_feed_success, upsert_attachment,
    upsert_document, upsert_feed, validate_document,
)


def upsert_content(cur, document_id, article):
    cur.execute(
        """
        SELECT cd.content_id, left(d.body_text, 200)
        FROM source_document d
        LEFT JOIN content_document cd ON cd.document_id = d.document_id AND cd.item_key = %s
        WHERE d.document_id = %s
        """,
        (article["external_id"], document_id),
    )
    content_id, preview = cur.fetchone()

    if preview is None and article.get("preview") is not None:
        preview = article["preview"][:200]

    if content_id is not None:
        cur.execute(
            """
            UPDATE content SET title = %s, content_date = %s,
                preview = COALESCE(%s, preview) WHERE content_id = %s
            """,
            (article["title"], get_content_date(article), preview, content_id),
        )

        return content_id

    cur.execute(
        """
        INSERT INTO content (content_type, title, preview, content_date)
        VALUES ('MOEL', %s, %s, %s) RETURNING content_id
        """,
        (article["title"], preview, get_content_date(article)),
    )
    content_id = cur.fetchone()[0]

    cur.execute(
        "INSERT INTO content_document (content_id, document_id, item_key) VALUES (%s, %s, %s)",
        (content_id, document_id, article["external_id"]),
    )

    return content_id


def upsert_chunks(cur, document_id, content_id, attachment_id, attachment):
    if Path(attachment.get("original_filename") or "").suffix.lower() in (".hwp", ".hwpx"):
        cur.execute(
            """
            UPDATE document_attachment SET processing_status = 'skipped'
            WHERE attachment_id = %s
            """,
            (attachment_id,),
        )

        return {}

    chunks = attachment.get("chunks")

    if chunks is None:
        return {}

    model = attachment["embedding_model"]

    cur.execute("SELECT metadata->>'embedding_model' FROM source_document WHERE document_id = %s",
                (document_id,))
    previous = cur.fetchone()[0]

    if previous is not None and previous != model:
        raise ValueError("기존 게시물의 임베딩 모델을 바꿔 덮어쓸 수 없습니다.")

    cur.execute(
        "UPDATE source_document SET metadata = metadata || %s WHERE document_id = %s",
        (Jsonb({"embedding_model": model, "embedding_dimensions": EMBEDDING_DIMENSIONS}), document_id),
    )

    cur.execute(
        "UPDATE document_chunks SET is_current = FALSE WHERE attachment_id = %s AND is_current = TRUE",
        (attachment_id,),
    )

    result = {}

    for chunk in chunks:
        extraction = attachment.get("extraction_version", "v1")
        source_id = UUID(str(chunk["chunk_id"]))

        # 입력 해시가 바뀌어도 일부 원본 UUID는 같을 수 있어 DB 버전별 UUID를 사용
        identity = json.dumps([document_id, attachment_id, extraction,
                               chunk["chunk_version"], chunk["input_hash"], chunk["chunk_index"]])
        chunk_id = uuid5(source_id, identity)

        cur.execute(
            """
            SELECT chunk_id, chunk_text, page_start, page_end, source_sha256
            FROM document_chunks WHERE attachment_id = %s AND extraction_version = %s
              AND chunker_version = %s AND input_hash = %s AND chunk_index = %s
            """,
            (attachment_id, extraction, chunk["chunk_version"], chunk["input_hash"], chunk["chunk_index"]),
        )
        existing = cur.fetchone()

        if existing:
            if existing[1:] != (chunk["text"], chunk.get("page_start"), chunk.get("page_end"),
                                attachment.get("sha256")):
                raise ValueError("같은 청크 버전의 원문이 달라 기존 근거를 변경할 수 없습니다.")

            chunk_id = existing[0]

            cur.execute(
                "UPDATE document_chunks SET is_current = TRUE, "
                "source_file_key = COALESCE(%s, source_file_key) WHERE chunk_id = %s",
                (attachment.get("storage_key"), chunk_id),
            )
        else:

            cur.execute(
                """
                INSERT INTO document_chunks (
                    chunk_id, document_id, attachment_id, content_id, source_file_key,
                    source_sha256, extraction_version, chunker_version, is_current,
                    chunk_index, page_start, page_end, chunk_text, embedding, input_hash
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, %s, %s, %s, %s, %s)
                """,
                (chunk_id, document_id, attachment_id, content_id,
                 attachment.get("storage_key"), attachment.get("sha256"),
                 extraction, chunk["chunk_version"], chunk["chunk_index"], chunk.get("page_start"),
                 chunk.get("page_end"), chunk["text"], chunk["embedding"], chunk["input_hash"]),
            )

        result[str(source_id)] = str(chunk_id)

    cur.execute(
        """
        UPDATE document_attachment SET processing_status = 'processed'
        WHERE attachment_id = %s
        """,
        (attachment_id,),
    )

    return result


def save_moel_document(feed, article, attachments, connection=None):
    """게시물 단위 원자적 적재와 DB 근거 UUID인 chunk_ids 반환

    같은 게시물의 모델 변경 거부와 동일 버전 벡터 보존
    connection 전달 시 호출자 트랜잭션 안에서 저장점 사용
    """

    validate_document(feed, article, attachments)

    if connection is None:
        with get_connection() as connection:
            return save_moel_document(feed, article, attachments, connection=connection)

    with connection.transaction():
        with connection.cursor() as cur:
            feed_id = upsert_feed(cur, feed)
            # UPSERT가 원문 행을 잠그므로 동시 최초 적재도 콘텐츠를 중복 생성하지 않음
            # 동일 원문을 다시 적재할 때 이미 교정한 기호가 되돌아가지 않도록 합니다.
            document_id = upsert_document(cur, feed_id, article, preserve_corrected_body=True)
            content_id = upsert_content(cur, document_id, article)

            chunk_ids = {}

            for attachment in attachments:
                attachment_id = upsert_attachment(cur, document_id, content_id, attachment)
                chunk_ids.update(upsert_chunks(cur, document_id, content_id, attachment_id, attachment))

            cur.execute(
                """
                UPDATE source_document SET processing_status = CASE
                    WHEN EXISTS (SELECT 1 FROM document_attachment
                                 WHERE document_id = %s AND processing_status NOT IN ('processed', 'skipped'))
                    THEN 'partial' ELSE 'processed' END
                WHERE document_id = %s
                """,
                (document_id, document_id),
            )
            mark_feed_success(cur, feed_id, document_id)

    return {"document_id": document_id, "content_id": content_id,
            "attachment_count": len(attachments), "chunk_count": len(chunk_ids), "chunk_ids": chunk_ids}
