"""기존 사이렌의 이미지 객체 키만 갱신합니다. 본문·벡터는 보존합니다."""
from uuid import UUID

from app.sirens_processing import RecordError
from app.sirens_image_keys import validate_image_key


def image_url(record):
    value = record.get("원본이미지")
    if not value:
        return None
    if isinstance(value, str) and value.startswith("downloaded_cards/"):
        return None
    # image_url은 기존 컬럼명을 유지하되 값은 영구 객체 키로 저장합니다.
    return validate_image_key(value, record_id=record.get("id"))


def sync_image_url(connection, record):
    """호출자의 트랜잭션 안에서 UUID와 출처를 대조한 뒤 객체 키를 반영합니다."""
    record_id = str(UUID(str(record["id"])))
    url = image_url(record)
    if not url:
        raise RecordError("original_image_key_missing")
    row = connection.execute(
        "SELECT id, source_image_url, image_url FROM public.sirens WHERE id = %s FOR UPDATE",
        (record_id,),
    ).fetchone()
    if row is None:
        return "missing"
    if record.get("이미지링크") and row[1] and record["이미지링크"] != row[1]:
        raise RecordError("image_source_identity_mismatch")
    connection.execute(
        "UPDATE public.sirens SET image_url = %s WHERE id = %s AND image_url IS DISTINCT FROM %s",
        (url, record_id, url),
    )
    connection.execute(
        """
        UPDATE public.document_attachment AS a SET storage_url = %s
        FROM public.content_attachment AS ca, public.sirens AS s
        WHERE s.id = %s AND ca.content_id = s.content_id
          AND ca.attachment_id = a.attachment_id
          AND a.source_url = s.source_image_url
          AND a.storage_url IS DISTINCT FROM %s
        """,
        (url, record_id, url),
    )
    return "unchanged" if row[2] == url else "updated"
