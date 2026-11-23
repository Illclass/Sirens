"""재해조사보고서와 법령 원문의 S3 키."""
import re
from datetime import date


def investigation_storage_key(post_id, file_id, digest):
    if not all(isinstance(value, str) and re.fullmatch(r"[0-9]+", value) for value in (post_id, file_id)):
        raise ValueError("재해조사보고서 게시물 또는 첨부 ID가 올바르지 않습니다.")

    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("재해조사보고서 원본의 SHA-256이 올바르지 않습니다.")

    return f"moel/investigation/originals/{post_id}/{file_id}/{digest}.pdf"


def law_original_storage_key(law_id, mst, effective, digest):
    if not all(isinstance(value, str) and value.isascii() and value.isdigit() for value in (law_id, mst)):
        raise ValueError("법령 원본의 법령 ID 또는 MST가 올바르지 않습니다.")

    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("법령 원본의 SHA-256이 올바르지 않습니다.")

    return f"laws/originals/{law_id}/{mst}/{date.fromisoformat(effective).isoformat()}/{digest}.xml"
