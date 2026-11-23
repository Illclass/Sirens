"""내용 해시를 검증한 원본을 S3에 저장."""
import hashlib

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
