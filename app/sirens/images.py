"""실행 시 설정을 읽고 원본 카드 S3 보관과 JSON·DB 객체 키 반영"""
import hashlib
import json
import os
from contextlib import ExitStack
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from uuid import UUID

from dotenv import load_dotenv
from PIL import Image
from psycopg.pq import TransactionStatus

from app.db.sirens.images import sync_image_key
from app.db.sirens.image_schema import require_image_schema
from app.paths import DATA_DIR, ENV_FILE
from app.sirens.processing import RecordError, save_json
from app.sirens.image_keys import validate_image_key
from app.storage.originals import remove_local_original
from app.storage.s3_client import S3BucketSettings, create_s3_client, error_code


FORMATS = {"PNG": ("png", "image/png"), "JPEG": ("jpg", "image/jpeg"),
           "WEBP": ("webp", "image/webp"), "GIF": ("gif", "image/gif")}


def cleanup_committed_image(connection, directory, record, *, store=None):
    if getattr(getattr(connection, "info", None), "transaction_status", None) != TransactionStatus.IDLE:
        return

    cards = Path(directory).resolve() / "downloaded_cards"
    filename = (record.get("수집정보") or {}).get("source_filename")

    if filename and Path(filename).name == filename and (cards / filename).is_file():
        candidates = [cards / filename]
    else:
        title = record.get("제목")
        candidates = [path for path in cards.iterdir() if path.stem == title and path.is_file()] if cards.is_dir() else []

    if len(candidates) != 1 or candidates[0].resolve() != candidates[0]:
        return

    settings = store.settings if store is not None else S3Settings.from_environment()
    client = store.client if store is not None else create_s3_client(settings)
    key = validate_image_key(record["원본이미지"], record_id=record["id"], prefix=settings.prefix)
    digest = Path(key).stem
    source = candidates[0]
    remove_local_original(source, key, digest, settings=settings, client=client, record_archive=True)


@dataclass(frozen=True)
class S3Settings(S3BucketSettings):
    prefix: str = "sirens/originals"
    public_base_url: str | None = None

    configuration_error = RecordError

    def __post_init__(self):
        super().__post_init__()

        if not self.prefix or any(part in ("", ".", "..") for part in self.prefix.split("/")):
            raise RecordError("invalid_s3_prefix")

        parsed = urlsplit(self.base_url)

        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise RecordError("invalid_s3_public_base_url")

    @property
    def base_url(self):
        default = (f"https://s3.{self.region}.amazonaws.com/{self.bucket}" if "." in self.bucket
                   else f"https://{self.bucket}.s3.{self.region}.amazonaws.com")

        return (self.public_base_url or default).rstrip("/")

    @classmethod
    def from_environment(cls):
        return cls(*cls._bucket_environment(),
                   os.getenv("S3_PREFIX", "sirens/originals"), os.getenv("S3_PUBLIC_BASE_URL") or None)


def original_path(record, directory):
    value = record.get("원본이미지")

    if not isinstance(value, str) or urlsplit(value).scheme:
        raise RecordError("missing_local_original_image")

    allowed = (directory / "downloaded_cards").resolve()
    path = (directory / value).resolve()

    if not path.is_relative_to(allowed) or not path.is_file():
        raise RecordError("original_image_missing_or_outside_downloaded_cards")

    return path


class S3ImageStore:
    def __init__(self, settings, client):
        self.settings = settings
        self.client = client

    def _head(self, key):
        try:
            return self.client.head_object(Bucket=self.settings.bucket, Key=key)
        except Exception as error:
            if error_code(error) in {"404", "NoSuchKey", "NotFound"}:
                return None

            raise  # 403 등을 파일 없음으로 취급하지 않음

    def _verify(self, head, digest):
        if not head or head.get("Metadata", {}).get("sha256") != digest or head.get("ContentLength", 0) <= 0:
            raise RecordError("s3_object_verification_failed")

    def access_url(self, key, *, expires_in=900):
        """표시할 때만 URL을 생성 반환된 서명 URL은 DB·JSON에 저장하지 않음"""

        validate_image_key(key, prefix=self.settings.prefix)

        if self.settings.public_base_url:
            return self.settings.base_url + "/" + quote(key, safe="/")

        if type(expires_in) is not int or not 1 <= expires_in <= 3600:
            raise RecordError("invalid_image_url_expiration")

        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.settings.bucket, "Key": key},
            ExpiresIn=expires_in,
        )

    def upload(self, record, directory):
        record_id = str(UUID(str(record["id"])))
        current = record.get("원본이미지", "")

        if isinstance(current, str) and not current.startswith("downloaded_cards/"):
            key = current

            if urlsplit(current).scheme:
                parsed = urlsplit(current)

                if parsed.scheme != "https" or parsed.query or parsed.fragment or parsed.username or parsed.password:
                    raise RecordError("invalid_legacy_image_url")

                # 이전 버전의 S3 URL과 설정된 CloudFront URL을 키로 전환
                bases = {
                    self.settings.base_url,
                    f"https://{self.settings.bucket}.s3.{self.settings.region}.amazonaws.com",
                    f"https://s3.{self.settings.region}.amazonaws.com/{self.settings.bucket}",
                }
                base = next((base + "/" for base in bases if current.startswith(base + "/")), None)

                if base is None:
                    raise RecordError("original_image_url_not_in_configured_storage")

                key = unquote(current[len(base):])

            validate_image_key(key, record_id=record_id, prefix=self.settings.prefix)
            digest = key.rsplit("/", 1)[1].split(".")[0]
            self._verify(self._head(key), digest)

            return key, False

        contents = original_path(record, directory).read_bytes()

        with Image.open(BytesIO(contents)) as image:
            if image.format not in FORMATS:
                raise RecordError("unsupported_original_image_format")

            suffix, content_type = FORMATS[image.format]
            image.verify()

        digest = hashlib.sha256(contents).hexdigest()
        key = f"{self.settings.prefix}/{record_id}/{digest}.{suffix}"

        head = self._head(key)
        uploaded = False

        if head is None:
            try:
                self.client.put_object(
                    Bucket=self.settings.bucket, Key=key, Body=contents,
                    ContentType=content_type, Metadata={"sha256": digest},
                    IfNoneMatch="*",
                )
                uploaded = True
            except Exception as error:
                if error_code(error) not in {"412", "PreconditionFailed"}:
                    raise

            head = self._head(key)

        self._verify(head, digest)

        return key, uploaded


def json_paths(directory, paths=None):
    candidates = paths if paths is not None else [directory / "all_accidents.json", directory / "structured"]
    results = []

    for candidate in candidates:
        path = Path(candidate)

        if path.is_dir():
            results.extend(sorted(path.glob("*.json")))
        elif path.is_file():
            results.append(path)
        elif paths is not None:
            raise RecordError("json_input_not_found")

    return list(dict.fromkeys(results))


def process_images(*, directory=None, paths=None, apply=False, sync_database=True,
                   max_images=None, store=None, connection=None):
    """파일별 JSON 저장을 확정한 뒤, 성공 건만 DB에 건별 반영"""

    directory = Path(directory) if directory is not None else DATA_DIR / "sirens"

    if max_images is not None and (type(max_images) is not int or max_images < 0):
        raise ValueError("이미지 처리 한도는 0 이상의 정수여야 합니다.")

    summary = {"mode": "apply" if apply else "preview", "scanned": 0, "uploaded": 0,
               "reused": 0, "json_updated": 0, "database_updated": 0,
               "database_unchanged": 0, "database_missing": 0, "failed": 0,
               "deferred": 0, "errors": [], "ready_files": []}

    def failed(path, stage, error):
        summary["failed"] += 1
        summary["errors"].append({"file": path.name, "stage": stage,
                                  "reason": str(error) if isinstance(error, RecordError) else f"{stage}_failed",
                                  "error_type": type(error).__name__})

        if apply:
            print(f"{path.name}: {stage} 실패 ({type(error).__name__})", flush=True)

    attempted = 0

    with ExitStack() as stack:
        if apply and sync_database:
            if connection is None:
                import psycopg

                load_dotenv(ENV_FILE)

                if not os.getenv("DATABASE_URL"):
                    raise RecordError("missing_database_url")

                connection = stack.enter_context(psycopg.connect(
                    os.environ["DATABASE_URL"], connect_timeout=5, autocommit=True,
                ))

            # 전체 건에 반복될 설정 오류는 S3 업로드·JSON 수정 전에 한 번만 알림
            require_image_schema(connection)

        for path in json_paths(directory, paths):
            try:
                raw = path.read_bytes()
                document = json.loads(raw)
                records = document if isinstance(document, list) else [document]

                if any(not isinstance(record, dict) for record in records):
                    raise RecordError("invalid_json_records")

                original = json.loads(raw)
            except Exception as error:
                failed(path, "json_read", error)
                continue

            ready = []

            for index, record in enumerate(records, start=1):
                record.pop("사고이미지", None)
                summary["scanned"] += 1

                if max_images is not None and attempted >= max_images:
                    summary["deferred"] += 1
                    continue

                attempted += 1

                try:
                    UUID(str(record["id"]))
                    value = record.get("원본이미지")

                    if not isinstance(value, str) or not value:
                        raise RecordError("missing_original_image")

                    if not apply:
                        if value.startswith("downloaded_cards/"):
                            original_path(record, directory)
                        elif not urlsplit(value).scheme:
                            validate_image_key(value, record_id=record["id"])

                        continue

                    print(f"{path.name} [{index}/{len(records)}] 원본 업로드·객체 확인 중", flush=True)

                    if store is None:
                        settings = S3Settings.from_environment()
                        store = S3ImageStore(settings, create_s3_client(settings))

                    key, uploaded = store.upload(record, directory)
                    record["원본이미지"] = key
                    summary["uploaded" if uploaded else "reused"] += 1
                    ready.append(record)
                    print("  업로드 완료" if uploaded else "  기존 객체 확인 완료", flush=True)
                except Exception as error:
                    failed(path, "upload", error)

            if not apply:
                continue

            if document != original:
                try:
                    # 임시 파일에 저장한 뒤 교체하므로 쓰기 실패 시 기존 JSON은 유지됨
                    save_json(path, document)
                    summary["json_updated"] += 1
                    print(f"{path.name}: JSON 저장 완료", flush=True)
                except Exception as error:
                    failed(path, "json_write", error)
                    continue  # JSON 저장 실패 건의 DB를 먼저 변경하지 않음

            if ready:
                summary["ready_files"].append(path.name)

            if sync_database:
                for index, record in enumerate(ready, start=1):
                    try:
                        print(f"{path.name} DB [{index}/{len(ready)}] 이미지 키 반영 중", flush=True)

                        with connection.transaction():
                            result = sync_image_key(connection, record)

                        summary[f"database_{result}"] += 1
                        print(f"  DB 반영 결과: {result}", flush=True)
                    except Exception as error:
                        failed(path, "database", error)
                        continue

                    if result != "missing":
                        try:
                            cleanup_committed_image(connection, directory, record, store=store)
                        except Exception as error:
                            failed(path, "local_cleanup", error)

    return summary
