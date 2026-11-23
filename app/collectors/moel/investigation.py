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
from app.storage.originals import read_archive_digest, restore_original

from .client import CollectionError, MoelClient, ORIGIN, is_valid_file
from .state import locked, write_json
from .storage import original_key


BOARD_URL = f"{ORIGIN}/info/dsstExaminRpt"
LIST_URL = f"{BOARD_URL}/list.do"
DETAIL_URL = f"{BOARD_URL}/view.do"
DOWNLOAD_URL = f"{ORIGIN}/common/downloadFile.do"
DEFAULT_ROOT = DATA_DIR / "moel" / "investigation"
INCREMENTAL_PAGES = 3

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
    return _parse_rows(BeautifulSoup(html, "html.parser"), source_url)


def _parse_rows(soup, source_url):
    table = soup.select_one(".board_list table")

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


def report_key(post_id, file_id, digest):
    return original_key("investigation", _id(post_id), _id(file_id), digest, ".pdf")


def report_original(root, post_id, attachment, *, restore_missing=True, settings=None, client=None):
    file_id = attachment["file_id"]
    source = original_path(root, post_id, file_id)

    if restore_missing and not source.exists():
        digest = attachment["sha256"]
        restore_original(source, report_key(post_id, file_id, digest), digest, settings=settings, client=client)

    return source


def _original_is_available(path, post_id, file_id, digest):
    if path.is_file():
        return pdf_sha256(path) == digest

    return read_archive_digest(path, lambda value: report_key(post_id, file_id, value)) == digest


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

        if known_hash and _original_is_available(target, post_id, file_id, known_hash):
            attachment["sha256"] = known_hash
        else:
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


def collect(root=DEFAULT_ROOT, *, pages=None, post_ids=(), baseline_size=100, max_pages=1000, client=None):
    pages = tuple(dict.fromkeys(pages or ()))

    if any(page < 1 for page in pages):
        raise ValueError("게시판 페이지는 1 이상이어야 합니다.")

    requested = list(dict.fromkeys(_id(post_id) for post_id in post_ids))
    root = Path(root).resolve()

    if baseline_size < 1 or max_pages < 1:
        raise ValueError("최초 수집 건수와 최대 페이지는 1 이상이어야 합니다.")

    client = client or MoelClient()

    if not pages and not requested:
        return _collect_incremental(root, client, baseline_size, max_pages)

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

        if not pages:
            targets = set(requested)

            for _, posts in _list_pages(client, max_pages):
                for post in posts:
                    if post["post_id"] in targets:
                        entries[post["post_id"]] = post

                if targets <= entries.keys():
                    break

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


def _list_pages(client, max_pages):
    seen = set()
    total = None
    last_page = None

    for page in range(1, max_pages + 1):
        url = f"{LIST_URL}?pageIndex={page}"
        soup = BeautifulSoup(client.html(url), "html.parser")
        total_text = _text(soup.select_one("span.total b")).replace(",", "")
        last_text = _text(soup.select_one(".page-total")).removeprefix("/").strip()

        if not total_text.isascii() or not total_text.isdigit():
            raise CollectionError("investigation_total_missing")

        rows = _parse_rows(soup, url)
        page_total = int(total_text)
        page_count = int(last_text) if last_text.isascii() and last_text.isdigit() else None

        if page == 1:
            total = page_total
            last_page = page_count if page_count is not None else (1 if total == len(rows) else None)

            if last_page is None or (last_page == 0 and total):
                raise CollectionError("investigation_page_limit_or_layout")
        elif page_total != total or page_count != last_page:
            raise CollectionError("investigation_list_changed_during_scan")

        for entry in rows:
            post_id = entry["post_id"]

            if post_id in seen:
                raise CollectionError("investigation_list_repeated_id")

            seen.add(post_id)

        if page >= last_page and len(seen) != total:
            raise CollectionError("investigation_list_count_mismatch")

        if not rows and page < last_page:
            raise CollectionError("investigation_list_empty_page")

        yield page, rows

        if page >= last_page:
            return

    raise CollectionError("investigation_page_limit_before_overlap")


def _current_report(root, post_id, entry=None):
    try:
        post = read_post(root, post_id)

        if entry and any(post[field] != entry[field] for field in ("accident_date", "published_date")):
            return False

        return all(
            _original_is_available(original_path(root, post_id, item["file_id"]), post_id,
                                   item["file_id"], item["sha256"])
            for item in post["attachments"]
        )
    except (CollectionError, OSError, ValueError):
        return False


def _read_incremental_state(root, path):
    state = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(state, dict) or not isinstance(state.get("baseline_ids"), list):
        raise CollectionError("invalid_investigation_collection_state")

    baseline = {_id(key) for key in state["baseline_ids"]}

    if state.get("version") == 1 and isinstance(state.get("excluded_ids"), list):
        excluded = {_id(key) for key in state["excluded_ids"]}

        if not baseline or baseline & excluded:
            raise CollectionError("invalid_investigation_collection_state")

        # 이전 형식에서는 다운로드 실패가 별도로 저장되지 않았다.
        missing = {key for key in baseline if not _current_report(root, key)}
        return baseline, baseline | excluded, excluded, {}, missing

    if (
        state.get("version") != 2
        or not isinstance(state.get("seen_ids"), list)
        or not isinstance(state.get("excluded_ids"), list)
        or not isinstance(state.get("pending"), dict)
    ):
        raise CollectionError("invalid_investigation_collection_state")

    seen = {_id(key) for key in state["seen_ids"]}
    excluded = {_id(key) for key in state["excluded_ids"]}
    pending = state["pending"]

    if (
        not baseline or not baseline <= seen or not excluded <= seen
        or baseline & excluded or not pending.keys() <= seen - excluded
    ):
        raise CollectionError("invalid_investigation_collection_state")

    for key, entry in pending.items():
        if (
            not isinstance(entry, dict) or entry.get("post_id") != key
            or entry.get("source_url") != f"{DETAIL_URL}?bbs_seq={key}"
            or any(not isinstance(entry.get(field), str) for field in ("accident_date", "published_date"))
        ):
            raise CollectionError("invalid_investigation_collection_state")

    return baseline, seen, excluded, pending, set()


def collected_incremental_ids(root):
    """Return posts collected after the baseline, including earlier successful runs."""
    state_path = local_path(root, "collection", "sync.json")
    with locked(local_path(root, "collection", "investigation.json")):
        if not state_path.exists():
            return []

        baseline, seen, excluded, pending, _ = _read_incremental_state(root, state_path)
        return sorted(seen - baseline - excluded - pending.keys())


def _collect_incremental(root, client, baseline_size, max_pages):
    state_path = local_path(root, "collection", "sync.json")

    with locked(local_path(root, "collection", "investigation.json")):
        initial = not state_path.exists()
        baseline, seen, excluded, pending, missing = (
            (set(), set(), set(), {}, set()) if initial else _read_incremental_state(root, state_path)
        )
        entries = {}

        for page, rows in _list_pages(client, max_pages):
            entries.update((entry["post_id"], entry) for entry in rows)

            if initial and page >= min(INCREMENTAL_PAGES, max_pages) and len(entries) >= baseline_size:
                break

            if (
                not initial
                and page >= INCREMENTAL_PAGES
                and rows
                and all(entry["post_id"] in seen for entry in rows)
                and missing <= entries.keys()
            ):
                break

        if initial:
            if not entries:
                raise CollectionError("no_investigation_baseline_posts")

            baseline = set(list(entries)[:baseline_size])
            excluded = entries.keys() - baseline
            pending.update((key, entries[key]) for key in entries if key in baseline)
        else:
            if not missing <= entries.keys():
                raise CollectionError("investigation_previous_baseline_post_missing")

            pending.update(
                (key, entry) for key, entry in entries.items()
                if key not in excluded
            )

        state = {
            "version": 2,
            "baseline_ids": sorted(baseline),
            "seen_ids": sorted(seen | entries.keys()),
            "excluded_ids": sorted(excluded),
            "pending": pending,
        }
        write_json(state_path, state)

        completed, current, errors = [], [], []

        for post_id, entry in list(pending.items()):
            if _current_report(root, post_id, entry):
                current.append(post_id)
            else:
                try:
                    _collect_post(client, root, entry)
                except (CollectionError, OSError, ValueError) as error:
                    errors.append({"post_id": post_id, "error": str(error)})
                    continue
                completed.append(post_id)

            del pending[post_id]

        write_json(state_path, state)

    return {
        "mode": "baseline" if initial else "incremental",
        "pages": page,
        "listed": len(entries),
        "baseline_size": len(baseline),
        "processed": len(completed),
        "skipped": len(current),
        "failed": len(errors),
        "post_ids": completed + current,
        "completed_post_ids": completed,
        "failed_pages": [],
        "errors": errors,
    }
