"""MOEL 원본을 내용 해시 기반 S3 키로 보관"""
import hashlib
import mimetypes
import re
from pathlib import Path

from app.collectors.moel.law_board import (
    AttachmentIntegrityError, attachment_format, attachment_path, numeric_id, read_file, verify_attachment,
)
from app.storage.s3_client import S3BucketSettings, create_s3_client, error_code


MIME_TYPES = {".pdf": "application/pdf", ".hwpx": "application/hwp+zip", ".hwp": "application/x-hwp"}


def validate_storage_key(key, *, board="press"):
    if (board not in {"press", "revision", "lawmaking", "instruction"} or not isinstance(key, str)
            or not re.fullmatch(rf"moel/{board}/originals/[0-9]+/[0-9]+/[a-f0-9]{{64}}\.(pdf|hwp|hwpx)", key)):
        raise ValueError("MOEL 원본 S3 키가 올바르지 않습니다.")

    return key


def upload_original(path, document_id, file_id, digest, *, settings=None, client=None):
    path = Path(path)
    key = validate_storage_key(original_key("press", document_id, file_id, digest, path.suffix.lower()))

    contents = path.read_bytes()

    if hashlib.sha256(contents).hexdigest() != digest:
        raise ValueError("업로드 전에 원본 파일이 변경됐습니다.")

    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return _store_original_bytes(key, contents, digest, content_type, settings=settings, client=client)


def _store_original_bytes(key, contents, digest, content_type, *, settings=None, client=None):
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


def original_key(board, post_id, file_id, digest, suffix):
    return f"moel/{board}/originals/{post_id}/{file_id}/{digest}{suffix}"


def upload_law_original(source, post_id, file_id, suffix, attachment, *, board, settings=None, client=None):
    try:
        contents = read_file(source)
    except FileNotFoundError as error:
        raise AttachmentIntegrityError("첨부 원본이 없습니다.") from error
    digest = attachment["sha256"]

    if hashlib.sha256(contents).hexdigest() != digest:
        raise AttachmentIntegrityError("원본 파일의 SHA-256이 수집 기록과 다릅니다.")

    key = original_key(board, post_id, file_id, digest, suffix)
    return _store_original_bytes(key, contents, digest, attachment["mime_type"], settings=settings, client=client)


def prepare_original(root, post_id, attachment):
    file_id = attachment["file_id"]

    if not numeric_id(file_id) or not attachment.get("source_url"):
        raise ValueError("첨부 ID 또는 원본 URL이 올바르지 않습니다.")

    filename = attachment["filename"]
    source = attachment_path(root, post_id, attachment)
    suffix = attachment_format(source, filename)
    digest = verify_attachment(source, attachment["sha256"])

    item = {
        "external_file_key": file_id, "original_filename": filename, "source_url": attachment["source_url"],
        "sha256": digest, "mime_type": MIME_TYPES.get(suffix), "storage_key": None,
    }

    return source, suffix, item


def store_originals(root, post, *, board):
    post_id = post["post_id"]
    prepared = [prepare_original(root, post_id, attachment) for attachment in post["attachments"]]
    keys = [item["external_file_key"] for _, _, item in prepared]

    if len(keys) != len(set(keys)):
        raise ValueError("중복된 첨부파일 ID가 있습니다.")

    return resolve_original_keys(prepared, post_id, board=board)


def resolve_original_keys(prepared, post_id, *, board, settings=None, client=None, verified_keys=None):
    keys = {}

    for source, suffix, item in prepared:
        if suffix not in MIME_TYPES:
            continue

        file_id = item["external_file_key"]

        if verified_keys is None:
            keys[file_id] = upload_law_original(
                source, post_id, file_id, suffix, item, board=board, settings=settings, client=client,
            )
        else:
            key = original_key(board, post_id, file_id, item["sha256"], suffix)

            if verified_keys.get(file_id) != key:
                raise ValueError("확인한 S3 원본 키가 현재 첨부와 다릅니다.")

            keys[file_id] = key

    return keys
