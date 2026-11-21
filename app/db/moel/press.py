"""고용노동부 원문·첨부파일·청크를 게시물 단위로 적재"""
import json
import math
import os
from datetime import date, datetime, time
from pathlib import Path
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb

from app.collectors.moel.storage import validate_storage_key
from app.paths import ENV_FILE


EMBEDDING_DIMENSIONS = 1536
EMBEDDING_MODELS = {"text-embedding-3-small"}
KST = ZoneInfo("Asia/Seoul")


def get_connection():
    load_dotenv(ENV_FILE)
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

    connection = psycopg.connect(database_url, connect_timeout=5, autocommit=True)

    try:
        register_vector(connection)
    except Exception:
        connection.close()
        raise

    return connection


def get_content_date(article):
    value = article.get("content_date")

    if value:
        if isinstance(value, str):
            value = datetime.fromisoformat(value)

        return value if value.tzinfo else value.replace(tzinfo=KST)

    published = article.get("published_date")

    if not published:
        raise ValueError("published_date 또는 content_date가 필요합니다.")

    if isinstance(published, str):
        published = date.fromisoformat(published)

    clock = article.get("published_time") or time.min

    if isinstance(clock, str):
        clock = time.fromisoformat(clock)

    return datetime.combine(published, clock, tzinfo=KST)


def validate_attachment(attachment, *, board="press"):
    if attachment.get("storage_key") is not None:
        validate_storage_key(attachment["storage_key"], board=board)

    for field in ("external_file_key", "source_url"):
        if not attachment.get(field):
            raise ValueError(f"첨부파일에 {field}이 없습니다.")

    chunks = attachment.get("chunks")

    if chunks is None:
        return

    if not chunks:
        raise ValueError("빈 청크 목록으로 기존 활성 청크를 변경할 수 없습니다.")

    if attachment.get("embedding_model") not in EMBEDDING_MODELS:
        raise ValueError("청크 임베딩 모델을 명시해야 합니다.")

    indices = [c["chunk_index"] for c in chunks]

    if any(type(i) is not int for i in indices) or sorted(indices) != list(range(len(chunks))):
        raise ValueError("청크 인덱스가 0부터 연속적이지 않습니다.")

    ids = [UUID(str(c["chunk_id"])) for c in chunks]

    if len(set(ids)) != len(ids):
        raise ValueError("중복된 청크 UUID입니다.")

    for chunk in chunks:
        if not isinstance(chunk.get("text"), str) or not chunk["text"].strip():
            raise ValueError("빈 청크 텍스트입니다.")

        if not chunk.get("input_hash") or not chunk.get("chunk_version"):
            raise ValueError("청크 해시 또는 버전이 없습니다.")

        vector = chunk.get("embedding")

        if vector is None or len(vector) != EMBEDDING_DIMENSIONS:
            raise ValueError(f"임베딩은 {EMBEDDING_DIMENSIONS}차원이어야 합니다.")

        if any(isinstance(v, bool) or not isinstance(v, (int, float))
               or not math.isfinite(v) for v in vector):
            raise ValueError("임베딩에 유효하지 않은 숫자가 있습니다.")

        start, end = chunk.get("page_start"), chunk.get("page_end")

        if any(type(p) is not int or p < 1 for p in (start, end) if p is not None):
            raise ValueError("페이지 번호는 양의 정수여야 합니다.")

        if start is not None and end is not None and end < start:
            raise ValueError("페이지 범위가 올바르지 않습니다.")

    if len({(c["chunk_version"], c["input_hash"]) for c in chunks}) != 1:
        raise ValueError("한 첨부파일에 서로 다른 청킹 버전이 섞였습니다.")


def upsert_feed(cur, feed):
    cur.execute(
        """
        INSERT INTO source_feed (code, organization, name, dataset_type, list_url)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (code) DO UPDATE SET
            organization = EXCLUDED.organization, name = EXCLUDED.name,
            dataset_type = EXCLUDED.dataset_type, list_url = EXCLUDED.list_url,
            updated_at = NOW()
        RETURNING feed_id
        """,
        tuple(feed[k] for k in ("code", "organization", "name", "dataset_type", "list_url")),
    )

    return cur.fetchone()[0]


def metadata_text(metadata, key, limit):
    value = metadata.get(key)
    value = value.strip() if isinstance(value, str) else ""
    return value if 0 < len(value) <= limit else None


def upsert_document(cur, feed_id, article):
    metadata = dict(article.get("metadata") or {})

    if "embedding_model" in metadata:
        raise ValueError("embedding_model은 첨부파일의 검증된 값으로 기록합니다.")

    cur.execute(
        """
        INSERT INTO source_document (
            feed_id, external_id, source_url, title, document_kind,
            department_name, contact_phone, source_category,
            published_date, published_time, body_text, metadata, raw_payload, payload_hash
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (feed_id, external_id) DO UPDATE SET
            source_url = EXCLUDED.source_url, title = EXCLUDED.title,
            document_kind = EXCLUDED.document_kind,
            department_name = COALESCE(EXCLUDED.department_name, source_document.department_name),
            contact_phone = COALESCE(EXCLUDED.contact_phone, source_document.contact_phone),
            source_category = COALESCE(EXCLUDED.source_category, source_document.source_category),
            published_date = EXCLUDED.published_date, published_time = EXCLUDED.published_time,
            body_text = COALESCE(EXCLUDED.body_text, source_document.body_text),
            metadata = source_document.metadata || EXCLUDED.metadata,
            raw_payload = COALESCE(EXCLUDED.raw_payload, source_document.raw_payload),
            payload_hash = COALESCE(EXCLUDED.payload_hash, source_document.payload_hash),
            updated_at = NOW()
        RETURNING document_id
        """,
        (feed_id, article["external_id"], article["source_url"], article["title"],
         article.get("document_kind", "press_release"), metadata_text(metadata, "department", 200),
         metadata_text(metadata, "contact_phone", 100), metadata_text(article, "source_category", 200),
         article.get("published_date"),
         article.get("published_time"), article.get("body_text"), Jsonb(metadata),
         Jsonb(article["raw_payload"]) if article.get("raw_payload") is not None else None,
         article.get("payload_hash")),
    )

    return cur.fetchone()[0]


def upsert_content(cur, document_id, article):
    cur.execute(
        "SELECT content_id FROM content_document WHERE document_id = %s AND item_key = %s",
        (document_id, article["external_id"]),
    )
    row = cur.fetchone()

    preview = article.get("preview")

    if preview is not None:
        preview = preview[:200]

    if row:
        cur.execute(
            """
            UPDATE content SET title = %s, content_date = %s,
                preview = COALESCE(%s, preview) WHERE content_id = %s
            """,
            (article["title"], get_content_date(article), preview, row[0]),
        )

        return row[0]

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


def upsert_attachment(cur, document_id, content_id, attachment):
    cur.execute(
        """
        INSERT INTO document_attachment (
            document_id, external_file_key, original_filename, source_url, storage_key, mime_type, sha256
        ) VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (document_id, external_file_key) DO UPDATE SET
            original_filename = COALESCE(EXCLUDED.original_filename, document_attachment.original_filename),
            source_url = EXCLUDED.source_url,
            storage_key = COALESCE(EXCLUDED.storage_key, document_attachment.storage_key),
            mime_type = COALESCE(EXCLUDED.mime_type, document_attachment.mime_type),
            sha256 = COALESCE(EXCLUDED.sha256, document_attachment.sha256)
        RETURNING attachment_id
        """,
        (document_id, attachment["external_file_key"], attachment.get("original_filename"),
         attachment["source_url"], attachment.get("storage_key"), attachment.get("mime_type"),
         attachment.get("sha256")),
    )
    attachment_id = cur.fetchone()[0]

    cur.execute(
        "INSERT INTO content_attachment (content_id, attachment_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (content_id, attachment_id),
    )

    return attachment_id


def upsert_chunks(cur, document_id, content_id, attachment_id, attachment):
    if Path(attachment.get("original_filename") or "").suffix.lower() in (".hwp", ".hwpx"):
        cur.execute(
            """
            UPDATE document_attachment SET processing_status = 'skipped',
                retry_count = 0, retry_at = NULL, last_error = NULL WHERE attachment_id = %s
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
        UPDATE document_attachment SET processing_status = 'processed',
            retry_count = 0, retry_at = NULL, last_error = NULL WHERE attachment_id = %s
        """,
        (attachment_id,),
    )

    return result


def validate_article(feed, article):
    for field in ("code", "organization", "name", "dataset_type", "list_url"):
        if not feed.get(field):
            raise ValueError(f"수집 게시판 정보에 {field}이 없습니다.")

    for field in ("external_id", "source_url", "title"):
        if not article.get(field):
            raise ValueError(f"게시물 정보에 {field}이 없습니다.")

    if not isinstance(article["title"], str) or len(article["title"]) > 500:
        raise ValueError("게시물 제목이 content.title 길이를 초과합니다.")

    get_content_date(article)


def validate_document(feed, article, attachments, *, board="press"):
    validate_article(feed, article)
    keys = [str(a["external_file_key"]) for a in attachments]

    if len(keys) != len(set(keys)):
        raise ValueError("중복된 첨부파일 키가 있습니다.")

    for attachment in attachments:
        validate_attachment(attachment, board=board)

    ids = [UUID(str(c["chunk_id"])) for a in attachments for c in a.get("chunks") or []]

    if len(ids) != len(set(ids)):
        raise ValueError("중복된 청크 UUID입니다.")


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
            document_id = upsert_document(cur, feed_id, article)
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
                    THEN 'partial' ELSE 'processed' END,
                    retry_count = 0, retry_at = NULL, last_error = NULL
                WHERE document_id = %s
                """,
                (document_id, document_id),
            )

    return {"document_id": document_id, "content_id": content_id,
            "attachment_count": len(attachments), "chunk_count": len(chunk_ids), "chunk_ids": chunk_ids}
