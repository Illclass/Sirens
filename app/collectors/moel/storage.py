"""MOEL 원본을 내용 해시 기반 S3 키로 보관"""
import hashlib
import mimetypes
import re
from pathlib import Path

from app.sirens.images import S3Settings, create_s3_client, error_code


def validate_storage_key(key, *, board="press"):
    if (board not in {"press", "revision", "lawmaking", "instruction"} or not isinstance(key, str)
            or not re.fullmatch(rf"moel/{board}/originals/[0-9]+/[0-9]+/[a-f0-9]{{64}}\.(pdf|hwp|hwpx)", key)):
        raise ValueError("MOEL 원본 S3 키가 올바르지 않습니다.")

    return key


def upload_original(path, document_id, file_id, digest, *, settings=None, client=None):
    path = Path(path)
    key = validate_storage_key(f"moel/press/originals/{document_id}/{file_id}/{digest}{path.suffix.lower()}")

    contents = path.read_bytes()

    if hashlib.sha256(contents).hexdigest() != digest:
        raise ValueError("업로드 전에 원본 파일이 변경됐습니다.")

    settings = settings or S3Settings.from_environment()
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
                ContentType=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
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
