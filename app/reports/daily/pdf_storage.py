"""생성된 일일 리포트 PDF를 검증하고 S3 키를 반환합니다."""
import hashlib
from pathlib import Path

from app.storage.originals import store_original_bytes
from app.storage.s3_client import S3BucketSettings, create_s3_client


def upload_report_pdfs(directory, report_date, domains, *, settings=None, client=None):
    files = {}

    for domain in (None, *domains):
        filename = f"{domain or 'index'}.pdf"
        contents = (Path(directory) / filename).read_bytes()

        if not contents.startswith(b"%PDF-"):
            raise ValueError(f"PDF 형식이 올바르지 않습니다. ({filename})")

        files[domain] = (filename, contents)

    settings = settings or S3BucketSettings.from_environment()
    client = client if client is not None else create_s3_client(settings)
    keys = {}

    # 내용별 키를 쓰면 재시도는 같은 객체를 재사용하고, 갱신 중에 기존 PDF 링크도 유지됩니다.
    for domain, (filename, contents) in files.items():
        digest = hashlib.sha256(contents).hexdigest()
        key = f"reports/{report_date}/{digest}/{filename}"
        keys[domain] = store_original_bytes(key, contents, digest, "application/pdf", settings=settings, client=client)

    return keys
