"""입법·행정예고 첨부 구조화와 공고 정보 추출"""
import argparse
import json
import re
from datetime import date, time
from pathlib import Path

from app.collectors.moel.lawmaking import DEFAULT_ROOT
from app.collectors.moel.law_board import attachment_format, attachment_path
from app.collectors.moel.state import write_json
from app.documents.chunkers.lawmaking import NOTICE_DATE
from scripts.moel.law_attachments import process_attachment


NOTICE_NUMBER = re.compile(r"고용노동부공고제([0-9]{4})[-‐–]([0-9]+)호")
DEADLINE = re.compile(
    rf"{NOTICE_DATE}(?:\([월화수목금토일](?:요일)?\))?(?:([0-9]{{1,2}}):([0-9]{{2}}))?까지"
)


def compact(text):
    return re.sub(r"\s+", "", text)


def attachment_roles(filename, document):
    name = re.sub(r"[\sㆍ·]", "", Path(filename).stem)
    roles = []

    if "대비표" in name or "신구조문대비" in name:
        roles.append("comparison")
    if "이유서" in name:
        roles.append("reasons")
    if not roles:
        if any(word in name for word in ("예고문", "공고문", "행정예고안", "입법예고안")):
            roles.append("notice")
        elif re.search(r"(?:개정령|개정|제정|폐지|가이드)\(?안\)?", name):
            roles.append("draft")

    if "comparison" not in roles and document:
        for text, _ in document_text(document):
            heading = re.sub(r"[\sㆍ·]", "", text)

            if heading == "신구조문대비표":
                roles.append("comparison")
                break

    return roles or ["unknown"]


def document_text(document):
    units = document["pages"] if document["source_format"] == "pdf" else document["sections"]

    for unit in units:
        for element in unit["elements"]:
            text = element.get("text")

            if text and element["type"] in {"paragraph", "heading_candidate"}:
                source = {
                    "attachment_file_id": document["attachment_file_id"],
                    "source_url": document["attachment_source_url"],
                    "element_id": element["element_id"],
                }
                source.update({key: unit[key] for key in ("page_number", "source_section") if key in unit})

                yield text, source


def notice_fields(sources):
    """의견 제출 문맥의 명시 날짜만 사용하고 상충하는 값은 보류"""

    numbers, deadlines = {}, {}

    for text, location in sources:
        value = compact(text)

        for match in NOTICE_NUMBER.finditer(value):
            numbers.setdefault(f"{match[1]}-{match[2]}", []).append({**location, "text": text})

        for match in DEADLINE.finditer(value):
            context = value[max(0, match.start() - 180):match.start()]
            following = value[match.end():match.end() + 100]

            if "의견" not in context or "제출" not in context + following:
                continue

            try:
                day = date(int(match[1]), int(match[2]), int(match[3])).isoformat()
                clock = time(int(match[4]), int(match[5])).isoformat(timespec="minutes") if match[4] else None
            except ValueError:
                continue

            deadlines.setdefault((day, clock), []).append({**location, "text": text})

    days = {day for day, _ in deadlines}
    times = {clock for _, clock in deadlines if clock is not None}

    return {
        "notice_number": next(iter(numbers)) if len(numbers) == 1 else None,
        "opinion_deadline": next(iter(days)) if len(days) == 1 else None,
        "opinion_deadline_time": next(iter(times)) if len(days) == len(times) == 1 else None,
        "notice_number_sources": [{"value": number, **source}
                                  for number, entries in numbers.items() for source in entries],
        "opinion_deadline_sources": [{"date": day, "time": clock, **source}
                                     for (day, clock), entries in deadlines.items() for source in entries],
    }


def process_notice(root, post, *, counts=None):
    if counts is None:
        counts = {"processed": 0, "reused": 0, "skipped": 0}

    attachments = []
    sources = [(post.get("body") or "", {"source_url": post["source_url"]})]

    for attachment in post["attachments"]:
        source = attachment_path(root, post["post_id"], attachment)
        suffix = attachment_format(source, attachment["filename"])
        document, structured_path = None, None

        if suffix in {".pdf", ".hwpx"}:
            output, reused = process_attachment(root, post, attachment)
            document = json.loads(output.read_bytes())
            structured_path = str(output.relative_to(root))
            counts["reused" if reused else "processed"] += 1
        else:
            counts["skipped"] += 1

        roles = attachment_roles(attachment["filename"], document)
        attachments.append({
            "attachment_file_id": attachment["file_id"],
            "original_filename": attachment["filename"],
            "source_url": attachment["source_url"],
            "roles": roles,
            "structured_path": structured_path,
        })

        if document:
            paragraphs = list(document_text(document))
            # 개정안 파일에 공고문이 합쳐져 있어도 공고 번호와 공고문 문구로 확인
            if "notice" in roles or (
                any(NOTICE_NUMBER.search(compact(text)) for text, _ in paragraphs)
                and any("공고합니다" in compact(text) for text, _ in paragraphs)
            ):
                sources.extend(paragraphs)

    output = root / "notices" / f"{post['post_id']}.json"
    if output.resolve() != output:
        raise ValueError("예고 정보 저장 경로에 심볼릭 링크가 포함되어 있습니다.")

    record = {key: post[key] for key in ("post_id", "notice_kind", "title", "registered_at", "source_url")}
    record.update(notice_fields(sources), attachments=attachments)

    try:
        saved = json.loads(output.read_bytes()) if output.is_file() else None
    except ValueError:
        saved = None

    if saved != record:
        write_json(output, record)

    return output


def run_structure(root=DEFAULT_ROOT, post_id=None):
    root = Path(root).resolve()
    records = root / "structured"

    if post_id is not None and not re.fullmatch(r"[0-9]+", post_id):
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    paths = [records / f"{post_id}.json"] if post_id else sorted(records.glob("*.json"))

    if not paths:
        raise ValueError("수집 기록이 없습니다.")

    result = {"processed": 0, "reused": 0, "skipped": 0, "failed": 0, "notices": [], "errors": []}

    for path in paths:
        try:
            post = json.loads(path.read_bytes())
            if (post["post_id"] != path.stem or post["notice_kind"] not in {"입법", "행정"}
                    or not isinstance(post["attachments"], list)):
                raise ValueError("입법·행정예고 수집 기록이 올바르지 않습니다.")

            output = process_notice(root, post, counts=result)
            result["notices"].append(str(output))
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            result["failed"] += 1
            result["errors"].append({"post_id": path.stem, "error": str(error)})

    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="생략하면 수집된 예고 게시물 전체 처리")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()

    try:
        result = run_structure(args.data_dir, args.post_id)
    except ValueError as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))

    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
