"""보관 기록에서 게시판 첨부 원본을 복구한다."""
from app.storage.originals import OriginalIntegrityError, read_archive_record, restore_original


def original_key(board, post_id, file_id, digest, suffix):
    return f"moel/{board}/originals/{post_id}/{file_id}/{digest}{suffix}"


def archived_attachment(path, board, post_id, file_id, digest=None):
    record = read_archive_record(path)

    if record is None or digest is not None and record["sha256"] != digest:
        return None

    suffix = path.suffix.lower()
    allowed = (".hwp", ".hwpx") if suffix in (".hwp", ".hwpx") else (suffix,)

    if record.get("key") not in {original_key(board, post_id, file_id, record["sha256"], ext) for ext in allowed}:
        raise OriginalIntegrityError("게시판 첨부의 S3 보관 기록이 일치하지 않습니다.")

    return record


def restore_attachment(path, board, post_id, file_id, digest=None, *, settings=None, client=None):
    if not path.exists() and (record := archived_attachment(path, board, post_id, file_id, digest)):
        restore_original(path, record["key"], record["sha256"], settings=settings, client=client)

    return path
