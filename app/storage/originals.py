"""내용 해시를 검증한 원본을 S3에 저장."""
import hashlib
import json
import os
import re
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

from botocore.exceptions import BotoCoreError, ClientError
from psycopg.pq import TransactionStatus

from app.storage.s3_client import S3BucketSettings, create_s3_client, error_code


class OriginalIntegrityError(ValueError):
    """보관 직전의 바이트가 검증된 해시와 일치하지 않음."""


def store_original_bytes(key, contents, digest, content_type, *, settings=None, client=None):
    if hashlib.sha256(contents).hexdigest() != digest:
        raise OriginalIntegrityError("보관할 원본의 SHA-256이 검증한 값과 다릅니다.")

    settings = settings or S3BucketSettings.from_environment()
    client = client if client is not None else create_s3_client(settings)

    def head():
        try:
            return client.head_object(Bucket=settings.bucket, Key=key)
        except Exception as error:
            if error_code(error) in {"404", "NoSuchKey", "NotFound"}:
                return None

            raise

    saved = head()

    if saved is None:
        try:
            client.put_object(
                Bucket=settings.bucket, Key=key, Body=contents,
                ContentType=content_type,
                Metadata={"sha256": digest}, IfNoneMatch="*",
            )
        except Exception as error:
            if error_code(error) not in {"412", "PreconditionFailed"}:
                raise

        saved = head()

    if (not saved or saved.get("Metadata", {}).get("sha256") != digest
            or saved.get("ContentLength") != len(contents)):
        raise ValueError("S3 원본 검증에 실패했습니다.")

    return key


def _publish_new(path, write, *, replace=False):
    if path.resolve() != path:
        raise OriginalIntegrityError("원본 경로에 심볼릭 링크가 포함되어 있습니다.")

    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        staging = Path(out.name)

        try:
            write(out)
            out.flush()
            os.fsync(out.fileno())

            if replace:
                os.replace(staging, path)
            else:
                os.link(staging, path)
        finally:
            staging.unlink(missing_ok=True)


def _marker(path):
    return path.with_suffix(path.suffix + ".archive.json")


def read_archive_record(path):
    marker = _marker(path)

    if marker.resolve() != marker:
        raise OriginalIntegrityError("원본 보관 기록 경로가 올바르지 않습니다.")

    try:
        record = json.loads(marker.read_bytes())
    except FileNotFoundError:
        return None

    digest = record.get("sha256") if isinstance(record, dict) else None

    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise OriginalIntegrityError("원본 보관 기록의 SHA-256이 올바르지 않습니다.")

    return record


def read_archive_digest(path, key_for_digest):
    record = read_archive_record(path)

    if record is None:
        return None

    digest = record["sha256"]

    if record.get("key") != key_for_digest(digest):
        raise OriginalIntegrityError("원본 보관 기록의 S3 키가 파일과 일치하지 않습니다.")

    return digest


def remember_original(path, key, digest, *, replace=False):
    marker = _marker(path)
    expected = {"key": key, "sha256": digest}

    if replace and read_archive_record(path) not in (None, expected):
        _verify_local(path, digest)
        _publish_new(marker, lambda out: out.write(json.dumps(expected).encode()), replace=True)
        return

    try:
        _publish_new(marker, lambda out: out.write(json.dumps(expected).encode()))
    except FileExistsError:
        if marker.resolve() != marker or json.loads(marker.read_bytes()) != expected:
            raise OriginalIntegrityError("기존 원본 보관 기록과 새 원본이 다릅니다.") from None


def _verify_object(key, digest, *, settings, client, output=None):
    response = client.get_object(Bucket=settings.bucket, Key=key)
    checksum = hashlib.sha256()

    with closing(response["Body"]) as body:
        while block := body.read(1024 * 1024):
            checksum.update(block)

            if output is not None:
                output.write(block)

    if checksum.hexdigest() != digest:
        raise OriginalIntegrityError("S3 원본의 SHA-256이 검증된 값과 다릅니다.")


def _verify_local(path, digest):
    if path.resolve() != path or not path.is_file():
        raise OriginalIntegrityError("검증할 로컬 원본이 없거나 경로가 올바르지 않습니다.")

    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != digest:
            raise OriginalIntegrityError("로컬 원본의 SHA-256이 검증된 값과 다릅니다.")


def restore_original(path, key, digest, *, settings=None, client=None):
    if path.is_file():
        _verify_local(path, digest)
        return path

    try:
        settings = settings or S3BucketSettings.from_environment()
        client = client if client is not None else create_s3_client(settings)
        _publish_new(path, lambda out: _verify_object(key, digest, settings=settings, client=client, output=out))
    except FileExistsError:
        _verify_local(path, digest)
    except (BotoCoreError, ClientError) as error:
        raise OriginalIntegrityError(f"S3 원본 복구 실패 ({error_code(error) or type(error).__name__})") from error

    return path


def remove_local_original(path, key, digest, *, settings=None, client=None, record_archive=False, replace=False):
    """적재가 커밋된 뒤 호출. 보관 기록과 S3 원본 바이트를 검증하고 제거한다."""
    if not record_archive and read_archive_digest(path, lambda _: key) != digest:
        raise OriginalIntegrityError("확인할 원본 보관 기록이 없습니다.")

    original = path.stat()
    _verify_local(path, digest)
    settings = settings or S3BucketSettings.from_environment()
    client = client if client is not None else create_s3_client(settings)
    _verify_object(key, digest, settings=settings, client=client)

    current = path.stat()
    revision = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")

    if path.resolve() != path or any(getattr(current, field) != getattr(original, field) for field in revision):
        raise OriginalIntegrityError("검증 중 로컬 원본이 변경됐습니다.")

    if record_archive:
        remember_original(path, key, digest, replace=replace)

    path.unlink()


def cleanup_committed_originals(connection, originals, *, settings=None, client=None, replace=False):
    """외부 DB 트랜잭션이 끝난 원본만 로컬에서 제거한다."""
    if (getattr(connection, "autocommit", False) is not True
            or connection.info.transaction_status != TransactionStatus.IDLE):
        return

    for path, key, digest in originals:
        remove_local_original(path, key, digest, settings=settings, client=client, record_archive=True, replace=replace)
