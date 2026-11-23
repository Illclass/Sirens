"""법령 게시판 게시물과 첨부 청크 적재"""
import json
from uuid import UUID, uuid5

from pgvector import Vector
from psycopg.types.json import Jsonb

from app.db.moel.source import (
    EMBEDDING_DIMENSIONS, get_content_date, mark_feed_success, upsert_attachment, upsert_document,
    upsert_feed, validate_document,
)


def upsert_content(cur, document_id, article):
    cur.execute(
        "SELECT content_id FROM content_document WHERE document_id = %s AND item_key = %s",
        (document_id, article["external_id"]),
    )
    row = cur.fetchone()
    fields = (article["title"], get_content_date(article), (article.get("body_text") or "")[:200])

    if row:
        cur.execute(
            "UPDATE content SET title = %s, content_date = %s, preview = %s WHERE content_id = %s",
            (*fields, row[0]),
        )
        return row[0]

    cur.execute(
        "INSERT INTO content (content_type, title, content_date, preview) "
        "VALUES ('LAW', %s, %s, %s) RETURNING content_id",
        fields,
    )
    content_id = cur.fetchone()[0]
    cur.execute(
        "INSERT INTO content_document (content_id, document_id, item_key) VALUES (%s, %s, %s)",
        (content_id, document_id, article["external_id"]),
    )

    return content_id


def upsert_chunks(cur, document_id, content_id, attachment_id, attachment):
    chunks = attachment.get("chunks")
    cur.execute(
        "UPDATE document_chunks SET is_current = FALSE WHERE attachment_id = %s AND is_current",
        (attachment_id,),
    )
    result = {}

    for chunk in chunks or []:
        source_id = UUID(chunk["chunk_id"])
        version = (attachment["extraction_version"], chunk["chunk_version"], chunk["input_hash"], chunk["chunk_index"])
        chunk_id = uuid5(source_id, json.dumps([document_id, attachment_id, *version]))
        start, end = chunk.get("page_start"), chunk.get("page_end")
        cur.execute(
            """
            INSERT INTO document_chunks AS saved (
                chunk_id, document_id, attachment_id, content_id, source_file_key, source_sha256,
                extraction_version, chunker_version, input_hash, chunk_index,
                page_start, page_end, chunk_text, embedding, is_current
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
            ON CONFLICT (attachment_id, extraction_version, chunker_version, input_hash, chunk_index)
                WHERE attachment_id IS NOT NULL
            DO UPDATE SET is_current = TRUE, source_file_key = EXCLUDED.source_file_key
            WHERE (saved.chunk_text, saved.page_start, saved.page_end, saved.source_sha256)
                  IS NOT DISTINCT FROM
                  (EXCLUDED.chunk_text, EXCLUDED.page_start, EXCLUDED.page_end, EXCLUDED.source_sha256)
            RETURNING chunk_id
            """,
            (chunk_id, document_id, attachment_id, content_id, attachment["storage_key"],
             attachment["sha256"], *version, start, end, chunk["text"], Vector(chunk["embedding"])),
        )
        row = cur.fetchone()

        if row is None:
            raise ValueError("같은 청크 버전의 원문 또는 출처가 달라졌습니다.")

        result[str(source_id)] = str(row[0])

    cur.execute(
        "UPDATE document_attachment SET processing_status = %s, retry_count = 0, "
        "retry_at = NULL, last_error = NULL WHERE attachment_id = %s",
        ("processed" if chunks else "skipped", attachment_id),
    )

    return result


def deactivate_removed_attachments(cur, document_id, attachments):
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


def save_law_document(feed, article, attachments, connection, *, board="revision", save_details=None,
                      complete_manifest=False, archive_originals=True):
    if not archive_originals and board != "instruction":
        raise ValueError("원문 URL 기반 적재는 훈령·예규·고시에만 지원됩니다.")

    validate_document(feed, article, attachments, board=board)

    for attachment in attachments:
        key = attachment.get("storage_key")

        if archive_originals and key is None and attachment.get("chunks"):
            raise ValueError("청크가 있는 첨부의 원본 S3 키가 필요합니다.")

        if key is not None:
            prefix = (f"moel/{board}/originals/{article['external_id']}/"
                      f"{attachment['external_file_key']}/{attachment.get('sha256')}.")

            if not key.startswith(prefix):
                raise ValueError("원본 S3 키가 게시물 ID·첨부 ID 또는 SHA-256과 다릅니다.")

    models = {a["embedding_model"] for a in attachments if a.get("chunks")}

    if len(models) > 1:
        raise ValueError("한 게시물에 여러 임베딩 모델이 섞였습니다.")

    with connection.transaction():
        with connection.cursor() as cur:
            feed_id = upsert_feed(cur, feed)
            document_id = upsert_document(cur, feed_id, article)
            content_id = upsert_content(cur, document_id, article)

            if models:
                model = models.pop()
                cur.execute("SELECT metadata->>'embedding_model' FROM source_document WHERE document_id = %s",
                            (document_id,))

                if cur.fetchone()[0] not in (None, model):
                    raise ValueError("기존 게시물의 임베딩 모델을 바꿔 덮어쓸 수 없습니다.")

                cur.execute("UPDATE source_document SET metadata = metadata || %s WHERE document_id = %s",
                            (Jsonb({"embedding_model": model, "embedding_dimensions": EMBEDDING_DIMENSIONS}), document_id))

            chunk_ids = {}

            for attachment in attachments:
                if not archive_originals:
                    cur.execute("""
                        SELECT storage_key, sha256 FROM document_attachment
                        WHERE document_id = %s AND external_file_key = %s
                        """, (document_id, attachment["external_file_key"]))
                    previous = cur.fetchone()

                    if previous and previous[0] is not None:
                        if previous[1] != attachment["sha256"]:
                            raise ValueError("보관된 원본과 다른 첨부를 보관 키 없이 덮어쓸 수 없습니다.")

                        attachment = {**attachment, "storage_key": previous[0]}

                attachment_id = upsert_attachment(cur, document_id, content_id, attachment)
                chunk_ids.update(upsert_chunks(cur, document_id, content_id, attachment_id, attachment))

            if complete_manifest:
                deactivate_removed_attachments(cur, document_id, attachments)

            if save_details is not None:
                save_details(cur, content_id, article)

            cur.execute(
                """
                UPDATE source_document SET processing_status = CASE WHEN EXISTS (
                    SELECT 1 FROM document_attachment
                    WHERE document_id = %s AND processing_status NOT IN ('processed', 'skipped')
                ) THEN 'partial' ELSE 'processed' END,
                    retry_count = 0, retry_at = NULL, last_error = NULL
                WHERE document_id = %s
                """,
                (document_id, document_id),
            )
            mark_feed_success(cur, feed_id, document_id)

    return {"document_id": document_id, "content_id": content_id,
            "attachment_count": len(attachments), "chunk_count": len(chunk_ids), "chunk_ids": chunk_ids}


def completed_versions(connection, keys, *, feed_code):
    if not keys:
        return {}

    return dict(connection.execute(
        """
        SELECT d.external_id, d.metadata->>'pipeline_version'
        FROM source_document d JOIN source_feed f USING (feed_id)
        JOIN content_document cd ON cd.document_id = d.document_id AND cd.item_key = d.external_id
        WHERE f.code = %s AND d.processing_status = 'processed' AND d.external_id = ANY(%s::text[])
        """,
        (feed_code, keys),
    ).fetchall())
