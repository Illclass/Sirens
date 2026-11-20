"""기존 사이렌의 이미지 객체 키만 갱신합니다. 본문·벡터는 보존합니다."""
from uuid import UUID

from app.sirens.processing import RecordError
from app.sirens.image_keys import validate_image_key


def image_key(record):
    value = record.get("원본이미지")
    if not value:
        return None

    if isinstance(value, str) and value.startswith("downloaded_cards/"):
        return None

    # 새 스키마의 image_key 컬럼에 영구 객체 키를 저장합니다.
    return validate_image_key(value, record_id=record.get("id"))


def sync_image_key(connection, record):
    """호출자의 트랜잭션 안에서 UUID와 출처를 대조한 뒤 객체 키를 반영합니다."""
    record_id = str(UUID(str(record["id"])))
    key = image_key(record)
    if not key:
        raise RecordError("original_image_key_missing")

    row = connection.execute(
        "SELECT id, source_image_url, image_key FROM public.sirens WHERE id = %s FOR UPDATE",
        (record_id,),
    ).fetchone()
    if row is None:
        return "missing"

    if record.get("이미지링크") and row[1] and record["이미지링크"] != row[1]:
        raise RecordError("image_source_identity_mismatch")

    connection.execute(
        "UPDATE public.sirens SET image_key = %s WHERE id = %s AND image_key IS DISTINCT FROM %s",
        (key, record_id, key),
    )

    connection.execute(
        """
        UPDATE public.document_attachment AS a SET storage_key = %s
        FROM public.content_attachment AS ca, public.sirens AS s
        WHERE s.id = %s AND ca.content_id = s.content_id
          AND ca.attachment_id = a.attachment_id
          AND a.source_url = s.source_image_url
          AND a.storage_key IS DISTINCT FROM %s
        """,
        (key, record_id, key),
    )

    digest = key.rsplit("/", 1)[1].split(".")[0]

    connection.execute(
        """
        UPDATE public.document_chunks AS c SET source_file_key = %s, source_sha256 = %s
        FROM public.document_attachment AS a, public.content_attachment AS ca, public.sirens AS s
        WHERE s.id = %s AND ca.content_id = s.content_id
          AND ca.attachment_id = a.attachment_id AND c.attachment_id = a.attachment_id
          AND c.content_id = s.content_id AND a.source_url = s.source_image_url
          AND (c.source_sha256 IS NULL OR c.source_sha256 = %s)
          AND (c.source_file_key IS DISTINCT FROM %s OR c.source_sha256 IS DISTINCT FROM %s)
        """,
        (key, digest, record_id, digest, key, digest),
    )

    return "unchanged" if row[2] == key else "updated"
