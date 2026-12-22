"""MOEL 공통 DB 연결, 원문·첨부 적재 및 입력 검증."""
import math
import os
from datetime import date, datetime, time
from uuid import UUID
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


def mark_feed_success(cur, feed_id, document_id):
    """같은 트랜잭션에서 적재 완료가 확인된 문서의 피드만 갱신한다."""
    cur.execute(
        """
        UPDATE source_feed AS f SET last_success_at = clock_timestamp()
        WHERE f.feed_id = %s AND EXISTS (
            SELECT 1 FROM source_document d
            WHERE d.document_id = %s AND d.feed_id = f.feed_id AND d.processing_status = 'processed'
        )
        """,
        (feed_id, document_id),
    )


def metadata_text(metadata, key, limit):
    value = metadata.get(key)
    value = value.strip() if isinstance(value, str) else ""
    return value if 0 < len(value) <= limit else None


def upsert_document(cur, feed_id, article, *, preserve_corrected_body=False):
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
            body_text = CASE
                WHEN %s AND EXCLUDED.payload_hash = source_document.payload_hash
                    AND length(regexp_replace(COALESCE(source_document.body_text, ''), '[^？�]', '', 'g'))
                      < length(regexp_replace(COALESCE(EXCLUDED.body_text, ''), '[^？�]', '', 'g'))
                    AND source_document.body_text IS NOT NULL
                THEN source_document.body_text
                ELSE COALESCE(EXCLUDED.body_text, source_document.body_text)
            END,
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
         article.get("payload_hash"), preserve_corrected_body),
    )

    return cur.fetchone()[0]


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
