from pathlib import Path
import os
import tempfile
import time
from threading import Lock
from urllib.parse import urlsplit
import zipfile

import pymupdf
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


session = requests.Session()
session.headers.update({"User-Agent": "SafeSiren/1.0 (public MOEL collector)"})

REQUEST_INTERVAL = 1.0
_last_request = None
_request_lock = Lock()

retry = Retry(
    total=3,
    backoff_factor=1,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET"],
)

adapter = HTTPAdapter(max_retries=retry)
session.mount("https://", adapter)
session.mount("http://", adapter)


def request(url: str, **kwargs):
    global _last_request

    with _request_lock:
        if _last_request is not None:
            time.sleep(max(0, REQUEST_INTERVAL - (time.monotonic() - _last_request)))

        _last_request = time.monotonic()

        return session.get(url, **kwargs)


def fetch_html(url: str) -> str:
    response = request(url, timeout=20)
    response.raise_for_status()

    response.encoding = response.apparent_encoding or "utf-8"
    return response.text


def is_valid_file(path: Path, ext: str | None = None) -> bool:
    if not path.is_file() or path.stat().st_size == 0:
        return False

    ext = (ext or path.suffix).lower()

    with path.open("rb") as f:
        header = f.read(8)

    if ext == ".pdf":
        if not header.startswith(b"%PDF"):
            return False

        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - 1024))
            if not f.read().rstrip().endswith(b"%%EOF"):
                return False

        try:
            with pymupdf.open(path, filetype="pdf") as document:
                if document.is_repaired or document.needs_pass or not document.page_count:
                    return False

                for page_number in range(document.page_count):
                    document.load_page(page_number)

            return True

        except (RuntimeError, ValueError):
            return False

    if ext == ".hwpx":
        return zipfile.is_zipfile(path)

    if ext == ".hwp":
        return header.startswith(
            bytes.fromhex("D0CF11E0A1B11AE1")
        )

    return False


def download_file(url: str, save_path: Path) -> Path:
    save_path.parent.mkdir(parents=True, exist_ok=True)

    candidates = [save_path]
    if save_path.suffix.lower() in (".hwp", ".hwpx"):
        other_ext = ".hwp" if save_path.suffix.lower() == ".hwpx" else ".hwpx"
        candidates.append(save_path.with_suffix(other_ext))

    for candidate in candidates:
        if not candidate.exists():
            continue
        if is_valid_file(candidate):
            return candidate

        # 손상된 원본은 별도 보존하고 같은 경로로 다시 받습니다.
        with tempfile.NamedTemporaryFile(
            dir=candidate.parent, prefix=candidate.name + ".",
            suffix=".corrupt", delete=False,
        ) as f:
            backup_path = Path(f.name)

        try:
            os.replace(candidate, backup_path)

        except BaseException:
            backup_path.unlink(missing_ok=True)
            raise

    # 실행마다 다른 임시 파일을 써서 다른 작업의 다운로드를 건드리지 않습니다.
    with tempfile.NamedTemporaryFile(
        dir=save_path.parent, prefix=save_path.name + ".",
        suffix=".part", delete=False,
    ) as f:
        temp_path = Path(f.name)

    try:
        with request(url, timeout=(10, 60), stream=True) as response:
            response.raise_for_status()

            with temp_path.open("wb") as f:
                for chunk in response.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)

                f.flush()
                os.fsync(f.fileno())

        if not is_valid_file(temp_path, save_path.suffix):
            if len(candidates) == 2 and is_valid_file(temp_path, candidates[1].suffix):
                save_path = candidates[1]
            else:
                raise ValueError(f"파일 형식 검증 실패: {url}")

        try:
            os.link(temp_path, save_path)

        except FileExistsError:
            if not is_valid_file(save_path):
                raise ValueError(f"기존 파일 검증 실패: {save_path}") from None

        return save_path

    finally:
        temp_path.unlink(missing_ok=True)


ORIGIN = 'https://www.moel.go.kr'


class CollectionError(Exception):
    """Credential-free collection failure code."""


class MoelClient:
    def __init__(self, *, session=None, interval=1.0, attempts=3):
        if interval < 0.5 or not 1 <= attempts <= 5:
            raise ValueError('invalid_request_limits')

        self.session = session or requests.Session()
        self.session.headers.update({'User-Agent': 'SafeSiren/1.0 (public MOEL collector)'})
        self.interval, self.attempts = interval, attempts
        self.last_request = None

    def request(self, url, **kwargs):
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.netloc != 'www.moel.go.kr':
            raise CollectionError('untrusted_source_url')

        for attempt in range(self.attempts):
            if self.last_request is not None:
                time.sleep(max(0, self.interval - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()

            try:
                response = self.session.get(url, timeout=(10, 60), allow_redirects=False, **kwargs)
            except requests.RequestException:
                if attempt + 1 == self.attempts:
                    raise CollectionError('network_unavailable') from None

                time.sleep(2 ** attempt)
                continue

            if response.status_code == 200:
                return response

            status = response.status_code
            response.close()

            if status not in {408, 429, 500, 502, 503, 504}:
                raise CollectionError(f'http_{status}')
            time.sleep(2 ** attempt)

        raise CollectionError('http_retry_exhausted')

    def html(self, url):
        response = self.request(url)

        try:
            response.encoding = 'utf-8'
            return response.text
        finally:
            response.close()

    def download(self, url, target: Path, *, max_bytes=100 * 1024 * 1024):
        target.parent.mkdir(parents=True, exist_ok=True)

        for attempt in range(self.attempts):
            response = self.request(url, stream=True)
            temporary = None

            try:
                content_type = response.headers.get('Content-Type', '').lower()
                if 'text/html' in content_type:
                    raise CollectionError('attachment_returned_html')

                fd, temporary = tempfile.mkstemp(dir=target.parent, prefix='.download-')
                size = 0
                with os.fdopen(fd, 'wb') as out:
                    for chunk in response.iter_content(64 * 1024):
                        size += len(chunk)
                        if size > max_bytes:
                            raise CollectionError('attachment_too_large')
                        out.write(chunk)
                    out.flush()
                    os.fsync(out.fileno())

                if not size:
                    raise CollectionError('empty_attachment')

                with open(temporary, 'rb') as downloaded:
                    prefix = downloaded.read(512).lstrip().lower()

                if prefix.startswith((b'<!doctype html', b'<html')):
                    raise CollectionError('attachment_returned_html')

                os.replace(temporary, target)
                return
            except requests.RequestException:
                if attempt + 1 == self.attempts:
                    raise CollectionError('download_interrupted') from None
            finally:
                response.close()
                if temporary and os.path.exists(temporary):
                    os.unlink(temporary)
