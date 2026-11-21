"""AWS 설정과 무관하게 영구 저장용 S3 객체 키를 검증"""
import re
from uuid import UUID

from app.sirens.processing import RecordError


def validate_image_key(value, *, record_id=None, prefix=None):
    if not isinstance(value, str) or any(part in ("", ".", "..") for part in value.split("/")):
        raise RecordError("invalid_original_image_key")

    if re.search(r"[\\?#:\x00-\x20]", value):
        raise RecordError("invalid_original_image_key")

    match = re.fullmatch(r"(.+)/([a-f0-9-]{36})/([a-f0-9]{64})\.(png|jpg|webp|gif)", value)

    if not match:
        raise RecordError("invalid_original_image_key")

    try:
        actual_id = str(UUID(match[2]))

        if record_id is not None and actual_id != str(UUID(str(record_id))):
            raise RecordError("image_key_identity_mismatch")
    except ValueError as error:
        if isinstance(error, RecordError):
            raise

        raise RecordError("invalid_original_image_key") from error

    if prefix is not None and match[1] != prefix:
        raise RecordError("image_key_prefix_mismatch")

    return value
