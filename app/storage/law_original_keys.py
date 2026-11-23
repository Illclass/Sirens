"""시행일별 법령 XML의 원본 보관 키."""
import re
from datetime import date


def law_original_storage_key(law_id, mst, effective, digest):
    if not all(isinstance(value, str) and value.isascii() and value.isdigit() for value in (law_id, mst)):
        raise ValueError("법령 원본의 법령 ID 또는 MST가 올바르지 않습니다.")

    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("법령 원본의 SHA-256이 올바르지 않습니다.")

    return f"laws/originals/{law_id}/{mst}/{date.fromisoformat(effective).isoformat()}/{digest}.xml"
