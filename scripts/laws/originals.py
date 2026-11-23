"""시행본별 XML의 S3 키와 로컬 복구 기록."""
from app.storage.law_original_keys import law_original_storage_key
from app.storage.originals import read_archive_digest, restore_original


def law_original_key(path, digest):
    _, law_id, mst, effective = path.stem.rsplit("_", 3)
    return law_original_storage_key(law_id, mst, effective, digest)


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
