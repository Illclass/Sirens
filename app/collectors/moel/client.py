from pathlib import Path
import os
import tempfile
import zipfile

import pymupdf
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


session = requests.Session()

retry = Retry(
    total=3,
    backoff_factor=1,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET"],
)

adapter = HTTPAdapter(max_retries=retry)
session.mount("https://", adapter)
session.mount("http://", adapter)


def fetch_html(url: str) -> str:
    response = session.get(url, timeout=20)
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
        with session.get(url, timeout=(10, 60), stream=True) as response:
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
