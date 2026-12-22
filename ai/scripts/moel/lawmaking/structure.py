"""입법·행정예고 첨부 구조화와 공고 정보 추출"""
import json
import re
from collections import defaultdict
from datetime import date, time
from functools import partial
from pathlib import Path

import pymupdf

from app.collectors.moel.lawmaking import DEFAULT_ROOT
from app.collectors.moel.law_board import attachment_format, attachment_path
from app.collectors.moel.state import write_json
from app.documents.chunkers.lawmaking import NOTICE_DATE, NOTICE_HEADINGS
from app.documents.pdf.moel.lawmaking import structure_lawmaking_pdf
from scripts.moel.law_common.structure_attachment import process_attachment as structure_attachment
from scripts.moel.law_common.cli import batch_main


PDF_VERSION = "pdf-v1"
process_attachment = partial(structure_attachment, structure_pdf=structure_lawmaking_pdf, pdf_version=PDF_VERSION)


NOTICE_NUMBER = re.compile(r"고용노동부공고제([0-9]{4})[-‐–]([0-9]+)호")
DEADLINE = re.compile(
    rf"{NOTICE_DATE}(?:\([월화수목금토일](?:요일)?\))?"
    r"(?:([0-9]{1,2})(?::([0-9]{2})|시(?:([0-9]{1,2})분)?))?까지"
)
DESCRIPTION_HEADINGS = {
    "purpose": {"제정이유", "개정이유", "제개정이유", "폐지이유", "제정취지", "개정취지", "추진배경", "제안이유"},
    "major_changes": {"주요내용", "주요제정내용", "주요개정내용", "주요변경내용", "고시내용"},
}
COMBINED_HEADINGS = {
    f"{reason}{joiner}{changes}"
    for reason in DESCRIPTION_HEADINGS["purpose"]
    for changes in DESCRIPTION_HEADINGS["major_changes"]
    for joiner in ("및", "와", "과", "")
}
DESCRIPTION_ENDS = NOTICE_HEADINGS | {
    "행정사항", "기타사항", "참고사항", "그밖의사항", "그밖의참고사항", "붙임", "부칙", "신구조문대비표",
}
SUBMISSION_SECTION = re.compile(
    r"^(?:(?:[0-9]+[.)]|[가-하][.)]|[※□◇◆○ㅇ◦•\xad-])\s*)*"
    r"(?:의견\s*(?:서\s*)?제출|제출\s*의견)(?:\s*(?:방법|안내|보내실\s*곳|접수처))?\s*(?:[:：]|$)"
)
SUBMISSION_METHOD = re.compile(
    r"^(?:(?:[0-9]+[.)]|[가-하][.)]|[※□◇◆○ㅇ◦•\xad-])\s*)*"
    r"(?P<label>전자\s*(?:우편|메일)|e-?mail|이메일|일반\s*우편|"
    r"우편\s*(?:주\s*소|제출)?|온라인\s*(?:제출|접수)|주\s*소)\s*"
    r"(?:\((?:이메일|전자우편)\)\s*)?[:：]\s*(?P<value>.*)$", re.IGNORECASE
)
SUBMISSION_EMAIL = re.compile(r"[\w.+-]+@(?:[a-z0-9-]+\.)+[a-z]{2,}(?![\w@-])", re.IGNORECASE | re.ASCII)
SUBMISSION_URL = re.compile(
    r"(?<![\w/@])(?:https?://(?:[a-z0-9-]+\.)+[a-z]{2,}|opinion\.lawmaking\.go\.kr)"
    r"(?![\w@:-])(?:[/?#][^\s<>\"'()\[\]가-힣]*)?", re.IGNORECASE
)
POSTAL_ADDRESS = re.compile(r"[가-힣]+(?:로|길)\s*\d+")
ADDRESS_CONTINUATION = re.compile(r"^[가-힣0-9 ,]+(?:부|과|팀|단|실|관|센터|[0-9][층동호])$")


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


def notice_paragraphs(document, roles):
    paragraphs = list(document_text(document))

    if "notice" in roles or is_notice_text("\n".join(text for text, _ in paragraphs)):
        return paragraphs

    return []


def is_notice_text(text):
    body = compact(text)
    return NOTICE_NUMBER.search(body) is not None and "공고합니다" in body


def repeal_clause(documents):
    """폐지안 전문에 쓰인 폐지 조항을 그대로 반환합니다."""

    clauses = {}

    for paragraphs in documents:
        for line in "\n".join(paragraphs).splitlines():
            text = line.strip()

            if re.fullmatch(r".{1,160}(?:고시|고시\s*제[^)]*호[^)]*\))(?:」|｣)?\s*(?:은|는|을|를)\s*폐지한다\.", text):
                clauses.setdefault(compact(text), text)

    return next(iter(clauses.values())) if len(clauses) == 1 else None


def notice_descriptions(documents):
    """명시된 절을 우선하고, 합쳐진 절은 분리하지 않고 원문 그대로 사용."""

    candidates = {key: {} for key in DESCRIPTION_HEADINGS}
    candidates["combined"] = {}

    for paragraphs in documents:
        field, lines = None, []

        def save_section():
            if field and lines:
                text = "\n".join(lines)
                normalized = compact(re.sub(r"[.。](?=\s*(?:\n|$))", "", text))
                candidates[field].setdefault(normalized, text)

        for paragraph in paragraphs:
            for line in paragraph.splitlines():
                line = line.strip()
                title, _, detail = line.partition(":")
                title = re.sub(r"^(?:[0-9]+[.)]|[가-하][.)]|[□◇◆])\s*", "", title)
                label = re.sub(r"(?:[0-9]+[.)])$", "", re.sub(r"[·ㆍ․]", "", compact(title)))
                next_field = next((key for key, headings in DESCRIPTION_HEADINGS.items() if label in headings), None)

                if label in COMBINED_HEADINGS:
                    next_field = "combined"

                if next_field or label in DESCRIPTION_ENDS:
                    save_section()
                    field = next_field
                    lines = [detail.strip()] if field and detail.strip() else []
                elif field and line:
                    lines.append(line)

        save_section()

    def select(sections):
        if not sections:
            return None

        longest = max(sections, key=len)
        return sections[longest] if all(key in longest for key in sections) else None

    return {key: select(candidates[key] or candidates["combined"]) for key in DESCRIPTION_HEADINGS}


def notice_submissions(documents):
    """의견 제출 안내에 실제로 적힌 접수처만 추출"""

    candidates = {field: {} for field in ("url", "email", "address")}

    def save(field, value):
        key = compact(value) if field == "address" else value
        candidates[field].setdefault(key, value)

    def save_urls(value):
        for match in SUBMISSION_URL.finditer(value):
            url = match[0].rstrip(".,;")
            save("url", url if "://" in url else f"https://{url}")

    def save_emails(value):
        for email in SUBMISSION_EMAIL.findall(value):
            if len(email) <= 255:
                save("email", email)

    for paragraphs in documents:
        body = re.sub(r"(https?:)\s*\n\s*(?=//)", r"\1", "\n".join(paragraphs))
        lines = [line.strip() for line in body.splitlines() if line.strip()]
        in_section = False
        multiple_addresses = False

        for index, line in enumerate(lines):
            following = lines[index + 1] if index + 1 < len(lines) else ""
            context = compact(line + following)

            if SUBMISSION_SECTION.match(line) or ("의견이있는" in context and "제출" in context):
                in_section = True
            elif re.match(r"^(?:[0-9]+[.)]\s*)?(?:기타\s*사항|참고\s*사항|그\s*밖의\s*사항|붙임|부칙|문의처)", line):
                in_section = False

            if not in_section:
                continue

            method = SUBMISSION_METHOD.match(line)

            if method:
                label = compact(method["label"]).lower()
                value = method["value"] or following

                if label in {"전자우편", "전자메일", "이메일", "email", "e-mail"}:
                    save_emails(value)
                elif label.startswith("온라인"):
                    save_urls(value)
                elif POSTAL_ADDRESS.search(value):
                    if method["value"] and ADDRESS_CONTINUATION.fullmatch(following):
                        separator = "" if len(following) == 1 else " "
                        value = f"{value}{separator}{following}"

                    save("address", value)

            for match in SUBMISSION_URL.finditer(line):
                after = compact(line[match.end():] + following)

                if re.match(r"^[)\]]*(?:을|를)?(?:통하여|통해)?온라인(?:으로|상에서)?(?:의견(?:을|서를)?)?제출", after):
                    save_urls(match[0])

            destination = re.match(
                r"^(?:[※ㅇ○-]\s*)?(?:제출\s*처|(?:제출\s*의견|의견\s*서)\s*보내실\s*곳)\s*[:：]\s*(.*)", line
            )

            if destination:
                address, *contact = re.split(r"\s*(?:[<(]\s*(?:전자\s*우편|이메일|팩스|전화)\s*[:：])", destination[1], 1)

                if POSTAL_ADDRESS.search(address):
                    save("address", address.strip())

                if contact and re.search(r"[<(]\s*(?:전자\s*우편|이메일)\s*[:：]", destination[1]):
                    save_emails(contact[0])

            for match in re.finditer(r"\((?:우\s*(?:편\s*번호\s*)?[:：]?\s*)?[0-9]{5}[^()\n]*\)", line):
                if POSTAL_ADDRESS.search(match[0]) and compact(line[match.end():] + following).startswith("에게제출"):
                    save("address", match[0])

            if "이후" in line and "우편" in line and POSTAL_ADDRESS.search(line + " " + following):
                multiple_addresses = True

        if multiple_addresses:
            candidates["address"][None] = None

    return {f"opinion_submission_{field}": next(iter(values.values()), None)
            if field == "email" or len(values) == 1 else None
            for field, values in candidates.items()}


def pdf_layout_sources(source, document):
    """PDF를 글자 좌표 기준 읽기 순서로 다시 읽음"""

    with pymupdf.open(source) as pdf:
        for page in pdf:
            rows = defaultdict(list)
            flags = pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES

            for block in page.get_text("rawdict", flags=flags)["blocks"]:
                for line in block.get("lines", []):
                    for span in line["spans"]:
                        for char in span["chars"]:
                            x, y = char["origin"]
                            rows[round(y, 1)].append((x, char["c"]))

            text = "\n".join("".join(char for _, char in sorted(row)) for _, row in sorted(rows.items()))
            yield text, {
                "attachment_file_id": document["attachment_file_id"],
                "source_url": document["attachment_source_url"],
                "page_number": page.number + 1,
            }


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
                clock = (time(int(match[4]), int(match[5] or match[6] or 0)).isoformat(timespec="minutes")
                         if match[4] else None)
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

    attachments, pdf_notices = [], []
    sources = [(post.get("body") or "", {"source_url": post["source_url"]})]

    for attachment in post["attachments"]:
        source = attachment_path(root, post["post_id"], attachment, board="lawmaking")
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

        paragraphs = notice_paragraphs(document, roles) if document else []

        if paragraphs:
            sources.extend(paragraphs)

            if suffix == ".pdf":
                pdf_notices.append((source, document))

    output = root / "notices" / f"{post['post_id']}.json"

    if output.resolve() != output:
        raise ValueError("예고 정보 저장 경로에 심볼릭 링크가 포함되어 있습니다.")

    record = {key: post[key] for key in ("post_id", "notice_kind", "title", "registered_at", "source_url")}
    record.update(notice_fields(sources), attachments=attachments)

    if pdf_notices and not record["opinion_deadline_sources"]:
        fallback = notice_fields(
            item for source, document in pdf_notices for item in pdf_layout_sources(source, document)
        )

        for key in ("opinion_deadline", "opinion_deadline_time", "opinion_deadline_sources"):
            record[key] = fallback[key]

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
    return batch_main(run_structure, DEFAULT_ROOT, __doc__)


if __name__ == "__main__":
    raise SystemExit(main())
