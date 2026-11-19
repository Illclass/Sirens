"""기존 사이렌의 이미지 주소만 갱신합니다. 본문·벡터는 보존합니다."""
from urllib.parse import urlsplit
from uuid import UUID

from app.sirens_processing import RecordError


def image_url(record):
    value = record.get("원본이미지")
    if not value:
        return None
    parsed = urlsplit(value)
    if not parsed.scheme:
        return None  # 업로드 전 로컬 경로는 DB URL로 저장하지 않습니다.
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RecordError("invalid_original_image_url")
    return value


def sync_image_url(connection, record):
    """호출자의 트랜잭션 안에서 UUID와 출처를 대조한 뒤 URL을 반영합니다."""
    record_id = str(UUID(str(record["id"])))
    url = image_url(record)
    if not url:
        raise RecordError("original_image_not_uploaded")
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
