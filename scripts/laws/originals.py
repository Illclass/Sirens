"""시행본별 XML의 S3 키와 로컬 복구 기록."""
import re
from datetime import date

from app.storage.originals import read_archive_digest, restore_original


def law_original_key(path, digest):
    _, law_id, mst, effective = path.stem.rsplit("_", 3)

    if not all(value.isascii() and value.isdigit() for value in (law_id, mst)):
        raise ValueError("법령 원본의 법령 ID 또는 MST가 올바르지 않습니다.")

    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("법령 원본의 SHA-256이 올바르지 않습니다.")

    return f"laws/originals/{law_id}/{mst}/{date.fromisoformat(effective).isoformat()}/{digest}.xml"


def restore_law_original(path, *, digest=None, settings=None, client=None):
    if path.is_file():
        return True

    saved_digest = read_archive_digest(path, lambda value: law_original_key(path, value))

    if digest is not None and saved_digest is not None and digest != saved_digest:
        raise ValueError("법령 원본의 DB 해시와 로컬 보관 기록이 다릅니다.")

    digest = digest or saved_digest

    if digest is None:
        return False

    restore_original(path, law_original_key(path, digest), digest, settings=settings, client=client)
    return True
