"""고용노동부 재해조사보고서 게시판의 공개 메타데이터와 PDF를 수집한다."""
import hashlib
import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from app.paths import DATA_DIR

from .client import CollectionError, MoelClient, ORIGIN, is_valid_file
from .state import locked, write_json


BOARD_URL = f"{ORIGIN}/info/dsstExaminRpt"
LIST_URL = f"{BOARD_URL}/list.do"
DETAIL_URL = f"{BOARD_URL}/view.do"
DOWNLOAD_URL = f"{ORIGIN}/common/downloadFile.do"
DEFAULT_ROOT = DATA_DIR / "moel" / "investigation"

DETAIL_FIELDS = {
    "업종": "industry",
    "기업규모": "company_size",
    "재해정도": "severity",
    "재해유형": "accident_type",
    "재해발생지역": "region",
}


def _text(tag):
    return " ".join(tag.get_text(" ", strip=True).split()) if tag else ""


def _date(value):
    try:
        return date.fromisoformat(value.replace(".", "-")).isoformat()
    except ValueError:
        raise CollectionError("invalid_investigation_date") from None


def _source_params(href, expected, base):
    parsed = urlsplit(urljoin(base, href))
    if parsed._replace(query="", fragment="").geturl() != expected:
        raise CollectionError("invalid_investigation_source_url")
    params = parse_qs(parsed.query)
    if any(len(values) != 1 for values in params.values()):
        raise CollectionError("ambiguous_investigation_source_url")
    return {key: values[0] for key, values in params.items()}


def _id(value):
    if not isinstance(value, str) or re.fullmatch(r"[0-9]+", value) is None:
        raise CollectionError("invalid_investigation_id")
    return value


def parse_list(html, source_url):
    table = BeautifulSoup(html, "html.parser").select_one(".board_list table")
    if table is None:
        raise CollectionError("investigation_list_layout_changed")

    posts = []
    for row in table.select("tbody tr"):
        link = row.select_one('td[aria-label="재해개요"] a[href]')
        if link is None:
            if row.select_one('[aria-label="재해발생일자"], [aria-label="등록일자"]'):
                raise CollectionError("investigation_list_row_missing_link")
            continue
        post_id = _id(_source_params(link["href"], DETAIL_URL, source_url).get("bbs_seq"))
        posts.append({
            "post_id": post_id,
            "source_url": f"{DETAIL_URL}?bbs_seq={post_id}",
            "list_url": source_url,
            "accident_date": _date(_text(row.select_one('[aria-label="재해발생일자"]'))),
            "published_date": _date(_text(row.select_one('[aria-label="등록일자"]'))),
        })
    return posts


def parse_detail(html, entry):
    soup = BeautifulSoup(html, "html.parser")
    fields = {
        _text(dt): _text(dt.find_next_sibling("dd"))
        for dt in soup.select(".board_view_wrap .b_info dt")
    }
    title = fields.get("제목")

    if not title or _date(fields.get("재해발생일자", "")) != entry["accident_date"]:
        raise CollectionError("investigation_list_detail_mismatch")

    attachments = {}
    for link in soup.select('.board_view_wrap a[href*="downloadFile.do?"]'):
        params = _source_params(link["href"], DOWNLOAD_URL, ORIGIN)
        if params.get("bbs_id") != "63" or params.get("bbs_seq") != entry["post_id"]:
            raise CollectionError("investigation_attachment_post_mismatch")
        if params.get("file_ext", "").lower() != "pdf":
            continue
        file_id = _id(params.get("file_seq"))
        filename = _text(link)
        if not filename.lower().endswith(".pdf"):
            continue  # 같은 링크가 '다운로드' 버튼에도 표시된다.
        attachments[file_id] = {
            "file_id": file_id,
            "original_filename": filename,
            "source_url": f"{DOWNLOAD_URL}?{urlencode(params)}",
        }
    if not attachments:
        raise CollectionError("investigation_pdf_missing")

    return {
        **entry,
        "title": title,
        **{key: fields.get(label) or None for label, key in DETAIL_FIELDS.items()},
        "attachments": list(attachments.values()),
    }


def original_path(root, post_id, file_id):
    return local_path(root, "attachments", _id(post_id), f"{_id(file_id)}.pdf")


def local_path(root, *parts):
    path = Path(root).resolve().joinpath(*parts)
    if path.resolve() != path:
        raise CollectionError("investigation_symlink_path")
    return path


def read_post(root, post_id):
    path = local_path(root, "raw", f"{_id(post_id)}.json")
    post = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(post, dict) or post.get("post_id") != post_id:
        raise ValueError("수집 기록의 게시물 ID가 파일명과 다릅니다.")
    if (
        not isinstance(post.get("title"), str) or not post["title"].strip()
        or post.get("source_url") != f"{DETAIL_URL}?bbs_seq={post_id}"
    ):
        raise ValueError("수집 기록의 제목 또는 출처가 올바르지 않습니다.")
    if any(not isinstance(post.get(field), str) for field in ("accident_date", "published_date")):
        raise ValueError("수집 기록에 사고일 또는 공개일이 없습니다.")
    _date(post["accident_date"])
    _date(post["published_date"])

    attachments = post.get("attachments")
    if not isinstance(attachments, list) or not attachments:
        raise ValueError("수집 기록에 첨부 PDF가 없습니다.")

    seen = set()
    for item in attachments:
        if not isinstance(item, dict):
            raise ValueError("첨부 정보가 올바르지 않습니다.")
        file_id = _id(item.get("file_id"))
        digest = item.get("sha256")
        if file_id in seen or not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise ValueError("첨부 ID가 중복되었거나 SHA-256이 올바르지 않습니다.")
        seen.add(file_id)

    return post


def pdf_sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _collect_post(client, root, entry):
    post_id = entry["post_id"]
    manifest = local_path(root, "raw", f"{post_id}.json")
    try:
        previous = read_post(root, post_id)
    except (CollectionError, FileNotFoundError, ValueError):
        previous = {"attachments": []}

    known_hashes = {item["file_id"]: item["sha256"] for item in previous["attachments"]}
    post = parse_detail(client.html(entry["source_url"]), entry)

    for attachment in post["attachments"]:
        file_id = attachment["file_id"]
        target = original_path(root, post_id, file_id)
        known_hash = known_hashes.get(file_id)

        if not (known_hash and target.is_file() and pdf_sha256(target) == known_hash):
            target.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=target.parent) as directory:
                pending = Path(directory) / target.name
                client.download(attachment["source_url"], pending)
                if not is_valid_file(pending, ".pdf"):
                    raise CollectionError("invalid_investigation_pdf")
                pending.replace(target)
        attachment["sha256"] = pdf_sha256(target)

    write_json(manifest, post)
    return post


def collect(root=DEFAULT_ROOT, *, pages=(1,), post_ids=(), client=None):
    pages = tuple(dict.fromkeys(pages))
    if not pages or any(page < 1 for page in pages):
        raise ValueError("게시판 페이지는 1 이상이어야 합니다.")
    requested = list(dict.fromkeys(_id(post_id) for post_id in post_ids))
    root = Path(root).resolve()
    if client is None:
        client = MoelClient()

    completed, errors, failed_pages = [], [], []

    with locked(local_path(root, "collection", "investigation.json")):
        entries = {}

        for page in pages:
            url = f"{LIST_URL}?pageIndex={page}"
            try:
                posts = parse_list(client.html(url), url)
            except (CollectionError, ValueError) as error:
                errors.append({"page": page, "error": str(error)})
                failed_pages.append(url)
                continue

            for entry in posts:
                entries.setdefault(entry["post_id"], entry)

        selected = requested or list(entries)
        for post_id in selected:
            if post_id not in entries:
                errors.append({"post_id": post_id, "error": "post_not_found_on_requested_pages"})
                continue
            try:
                _collect_post(client, root, entries[post_id])
            except (CollectionError, OSError, ValueError) as error:
                errors.append({"post_id": post_id, "error": str(error)})
                continue
            completed.append(post_id)

    return {
        "processed": len(completed),
        "failed": len(errors),
        "post_ids": selected,
        "completed_post_ids": completed,
        "failed_pages": failed_pages,
        "errors": errors,
    }
