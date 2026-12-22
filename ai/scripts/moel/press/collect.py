"""고용노동부 보도자료 수집 실행.

평소에는 새 글만 받습니다(이전 수집 지점까지). --since YYYY-MM-DD를 주면 그 날짜 글까지 목록을 내려가며
아직 받지 않은 과거 글을 받습니다(이미 완료한 글은 다시 받지 않음).
"""
import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path


from bs4 import BeautifulSoup

from app.collectors.moel.client import download_file
from app.collectors.moel.archives import archived_attachment
from app.collectors.moel.press import collect_press_detail, iter_press_pages
from app.collectors.moel.state import collection_lock, load_state, save_state
from app.paths import PROJECT_ROOT as ROOT


DATA = ROOT / "data" / "moel" / "press"
RAW = DATA / "raw"
ATTACHMENTS = DATA / "attachments"
STATE_PATH = DATA / "collection" / "state.json"


def now():
    return datetime.now(timezone.utc).isoformat()


def write_once(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists():
        return

    # 내용을 모두 기록한 뒤 최종 경로에 연결
    # 중간에 중단되어도 불완전한 파일이 원본 경로에 남지 않음
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent,
        prefix=path.name + ".", suffix=".tmp", delete=False,
    ) as f:
        temp_path = Path(f.name)

        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())

        except BaseException:
            temp_path.unlink(missing_ok=True)
            raise

    try:
        try:
            os.link(temp_path, path)

        except FileExistsError:
            pass

    finally:
        temp_path.unlink(missing_ok=True)


def original_digest(article: dict, html: str):
    # 원문과 파일을 다시 읽은 내용은 줄바꿈 표현이 다를 수 있음
    # 비교할 때만 통일하고 저장하는 원문은 그대로 보존
    html = html.replace("\r\n", "\n").replace("\r", "\n")
    soup = BeautifulSoup(html, "html.parser")
    content = soup.select_one("div.b_content.news_content")

    if content is None or "</html>" not in html.lower():
        raise ValueError("원본 문서의 본문 또는 끝부분이 없습니다.")

    # 조회수와 공통 화면은 제외하고 본문 안의 표·링크·이미지 변경은 구분
    body_html = re.sub(r">\s+<", "><", str(content)).strip()
    payload = dict(article)
    payload["attachments"] = sorted(
        article["attachments"], key=lambda item: item["external_file_key"],
    )

    text = json.dumps(payload, ensure_ascii=False, sort_keys=True)

    return hashlib.sha256((text + "\n" + body_html).encode("utf-8")).hexdigest()


def matches_original(json_path: Path, html_path: Path, digest: str):
    try:
        article = json.loads(json_path.read_text(encoding="utf-8"))
        html = html_path.read_text(encoding="utf-8")

        return original_digest(article, html) == digest

    except (OSError, ValueError, KeyError, TypeError):
        return False


def can_complete_original(json_path: Path, html_path: Path, article: dict, digest: str):
    try:
        if json_path.exists():
            saved = json.loads(json_path.read_text(encoding="utf-8"))

            if saved != article:
                return False

        if html_path.exists():
            html = html_path.read_text(encoding="utf-8")

            if original_digest(article, html) != digest:
                return False

        return True

    except (OSError, ValueError, KeyError, TypeError):
        return False


def save_original(article: dict, html: str):
    document_id = article["external_id"]
    digest = original_digest(article, html)
    json_text = json.dumps(article, ensure_ascii=False, indent=2)

    json_path = RAW / f"{document_id}.json"
    html_path = RAW / f"{document_id}.html"

    if matches_original(json_path, html_path, digest):
        return json_path, html_path

    if not can_complete_original(json_path, html_path, article, digest):
        version_dir = RAW / "revisions" / document_id
        json_path = version_dir / f"{digest}.json"
        html_path = version_dir / f"{digest}.html"

        # 과거에 손상된 수정본도 덮어쓰지 않고 보존
        recovery = 0

        while json_path.exists() or html_path.exists():
            if matches_original(json_path, html_path, digest):
                return json_path, html_path

            # 저장 중단으로 한쪽만 없는 경우에는 나머지 파일만 완성
            if can_complete_original(json_path, html_path, article, digest):
                break

            recovery += 1
            json_path = version_dir / f"{digest}_복구_{recovery}.json"
            html_path = version_dir / f"{digest}_복구_{recovery}.html"

    write_once(json_path, json_text)
    write_once(html_path, html)

    if not matches_original(json_path, html_path, digest):
        raise ValueError("저장한 원본의 내용 검증에 실패했습니다.")

    return json_path, html_path


def process_article(article: dict, previous=None):
    article = dict(article)
    document_id = article["external_id"]

    record = {
        "status": "completed",
        "source_url": article["source_url"],
        "title": article["title"],
        "published_date": article["published_date"],
        "files": [],
        "errors": [],
        "updated_at": now(),
    }

    try:
        if not document_id.isdigit():
            raise ValueError("게시물 ID가 올바르지 않습니다.")

        html = article.pop("_html")
        json_path, html_path = save_original(article, html)

        record["raw_json"] = str(json_path.relative_to(ROOT))
        record["raw_html"] = str(html_path.relative_to(ROOT))
        previous_files = {}

        if previous and previous.get("raw_json") == record["raw_json"]:
            previous_files = {item["external_file_key"]: item for item in previous.get("files", [])
                              if item.get("status") == "completed"}

        for attachment in article["attachments"]:
            file_key = attachment["external_file_key"]
            ext = Path(attachment["original_filename"]).suffix.lower()

            if not file_key.isdigit():
                record["errors"].append(f"잘못된 첨부파일 ID: {file_key}")
                continue

            save_path = ATTACHMENTS / document_id / f"{file_key}{ext}"

            try:
                if prior := previous_files.get(file_key):
                    archived = ROOT.resolve() / prior["path"]

                    if (archived.parent == save_path.parent.resolve() and archived.stem == file_key
                            and not archived.exists() and archived_attachment(archived, "press", document_id, file_key)):
                        record["files"].append(prior)
                        continue

                saved_path = download_file(attachment["source_url"], save_path)

                record["files"].append({
                    "external_file_key": file_key,
                    "path": str(saved_path.relative_to(ROOT)),
                    "status": "completed",
                })

            except Exception as error:
                record["errors"].append(f"{file_key}: {error}")

    except Exception as error:
        record["errors"].append(str(error))

    if record["errors"]:
        record["status"] = "failed"

    return record


def save_result(state: dict, article: dict):
    document_id = article["external_id"]
    previous = state.get(document_id, {})
    record = process_article(article, previous)

    # 조회 시각은 매번 바뀌므로 원문·첨부 경로가 달라진 경우만 새 변경으로 기록
    changed = any(previous.get(key) != record.get(key) for key in ("raw_json", "raw_html", "files"))
    record["revision"] = record["updated_at"] if changed else previous.get("revision")

    state[document_id] = record
    save_state(STATE_PATH, state)

    status = "완료" if record["status"] == "completed" else "실패"

    print(
        f"[{status}] {document_id} "
        f"| 파일 {len(record['files'])}개 "
        f"| 오류 {len(record['errors'])}개"
    )

    for error in record["errors"]:
        print("  오류:", error)


def retry_failures(state: dict):
    # 현재 목록에서 사라진 게시물도 저장된 주소로 다시 시도
    for document_id, previous in list(state.items()):
        if document_id.startswith("_") or previous.get("status") != "failed":
            continue

        source_url = previous.get("source_url")

        if not source_url and document_id.isdigit():
            source_url = (
                "https://www.moel.go.kr/news/enews/report/"
                f"enewsView.do?news_seq={document_id}"
            )

        if not source_url:
            continue

        try:
            article = collect_press_detail(
                source_url, previous.get("title"), previous.get("published_date"),
            )
            save_result(state, article)

        except Exception as error:
            previous["errors"] = [str(error)]
            previous["updated_at"] = now()
            save_state(STATE_PATH, state)
            print(f"[재시도 실패] {document_id}: {error}")


def run_collection(since=None):
    state = load_state(STATE_PATH)

    if since is not None:
        return run_backfill(state, since)

    # 목록을 끝까지 확인하기 전에 실패하면 이전 기준점을 그대로 유지
    # 앞 페이지를 저장했다는 이유로 다음 실행에서 뒷부분을 건너뛰지 않음
    if "_scan" not in state:
        state["_scan"] = {
            "known_ids": [key for key in state if key.isdigit()],
        }
        save_state(STATE_PATH, state)

    retry_failures(state)
    targets = set()

    try:
        for articles, failures in iter_press_pages(state["_scan"]["known_ids"]):
            for failure in failures:
                key = failure["external_id"] or (
                    f"row_{failure['page']}_{failure['row_index']}"
                )

                record = dict(state.get(key, {}))
                record.update({
                    "status": "failed",
                    "source_url": failure["source_url"],
                    "errors": [failure["error"]],
                    "updated_at": now(),
                })
                state[key] = record
                targets.add(key)
                save_state(STATE_PATH, state)
                print(f"[실패] {key}: {failure['error']}")

            for article in articles:
                targets.add(article["external_id"])
                save_result(state, article)

    except Exception as error:
        state["_list_error"] = {
            "status": "failed",
            "error": str(error),
            "updated_at": now(),
        }
        save_state(STATE_PATH, state)
        print("목록 수집 실패:", error)

        return 1

    state.pop("_list_error", None)
    state.pop("_scan", None)
    save_state(STATE_PATH, state)

    failed = sum(
        1 for key, record in state.items()
        if not key.startswith("_") and record.get("status") == "failed"
    )
    completed = sum(
        1 for key in targets if state[key]["status"] == "completed"
    )

    print(
        f"\n목록 확인 대상: {len(targets)}건"
        f"\n목록 처리 완료: {completed}건"
        f"\n전체 미해결 실패: {failed}건"
    )

    return 1 if failed else 0


def run_backfill(state, since):
    """since(YYYY-MM-DD)까지 과거 글을 받습니다. 증분 수집 기준점(_scan)은 건드리지 않습니다."""

    done = {key for key, record in state.items() if not key.startswith("_") and record.get("status") == "completed"}
    targets = set()

    try:
        for articles, failures in iter_press_pages(since=since, skip_ids=done):
            for failure in failures:
                key = failure["external_id"] or f"row_{failure['page']}_{failure['row_index']}"
                state[key] = {**state.get(key, {}), "status": "failed", "source_url": failure["source_url"],
                              "errors": [failure["error"]], "updated_at": now()}
                targets.add(key)
                save_state(STATE_PATH, state)
                print(f"[실패] {key}: {failure['error']}")

            for article in articles:
                targets.add(article["external_id"])
                save_result(state, article)

    except Exception as error:
        print("과거 목록 수집 실패:", error)
        return 1

    failed = sum(1 for key in targets if state.get(key, {}).get("status") == "failed")
    print(f"\n과거 수집({since}부터): 새로 받은 글 {len(targets) - failed}건, 실패 {failed}건")
    return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--since", type=lambda value: date.fromisoformat(value).isoformat(),
                        help="이 날짜(YYYY-MM-DD) 글까지 과거 목록을 내려가며 받지 않은 글을 받습니다")
    args = parser.parse_args(argv)
    try:
        with collection_lock(STATE_PATH.with_suffix(".lock")):
            return run_collection(args.since)

    except Exception as error:
        print("수집 중단:", error)

        return 1


if __name__ == "__main__":
    raise SystemExit(main())
