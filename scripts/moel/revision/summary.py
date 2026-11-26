"""게시글과 첨부에 명시된 개정 내용을 추출합니다."""
import re
from datetime import date
from xml.etree import ElementTree

import pymupdf

from app.collectors.moel.law_board import attachment_format, attachment_path, verify_attachment
from app.documents.hwp_text import read_hwp_paragraphs
from app.documents.hwpx import XmlBuilder, extract_hwpx
from scripts.moel.lawmaking.structure import pdf_layout_sources


SUMMARY_HEADING = re.compile(
    r"^(?:\d+[.)]\s*)?[<〈「◇■□\[]?\s*"
    r"(?:(?:개정|제안|제정)이유(?:및주요내용)?|주요내용)[>〉」\]]?[:：]?$"
)
SUMMARY_END = re.compile(
    r"^(?:\d+[.)]\s*)?(?:참고사항|관계법령|부칙|별표\d+.*|별지제?\d+.*|"
    r"<.*제공>|.*일부개정(?:령|법률)(?:안)?|신구조문대비표)$"
)
HEADER_VERSION = re.compile(r"\[\s*시행[^\]]+\]\s*\[(?P<version>[^\]]+)\]")
DATE = re.compile(r"(20\d{2})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.")
CHANGE_NOTE = re.compile(
    r"(?:<\s*(개\s*정|신\s*설)|\[\s*(본조신설|본조삭제|본항신설|전문개정|제목개정)|"
    r"\b(삭제)\s*<)(?P<dates>[^<>\[\]]+)[>\]]"
)
ARTICLE = re.compile(r"^\s*(제\s*\d+\s*조(?:의\s*\d+)?)(?:\s*\(([^)]+)\)|(?=\s*(?:삭제|<|$)))")
NEW_UNIT = re.compile(r"^(?:[①-⑳]|[0-9]{1,3}\.\s+|[가-하]\.\s+)")
AMENDING_START = re.compile(r"일부를\s*다음과\s*같이\s*개정한다[.]")
AMENDING_UNIT = re.compile(r"^(?:제\s*\d+\s*조(?:의\s*\d+)?|별\s*(?:표|지)\s*제?\s*\d+)")
HWPML_NBSP_DTD = re.compile(rb'<!DOCTYPE HWPML\s*\[\s*<!ENTITY nbsp\s+"&#160;">\s*\]>')
MAX_UNITS = 8


def compact(text):
    return re.sub(r"\s+", "", text)


def substantive_summary(text):
    """'개정이유 및 주요내용' 등 실제 제목 뒤의 본문만 사용합니다."""

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    results = []

    for index, line in enumerate(lines):
        # 고용노동부 HWPX는 제목의 이어지는 부분을 별도 문단에 넣기도 합니다.
        label = re.sub(r"^[◇◆■□<>〈〉\[\]\s]+|[◇◆■□<>〈〉\[\]\s]+$", "", line)
        label = re.sub(r"^\d+[.)]\s*", "", label)

        if not SUMMARY_HEADING.fullmatch(compact(label)):
            continue

        section = []

        for value in lines[index + 1:]:
            normalized = compact(value)

            if normalized in {"및주요내용", "◇"}:
                continue

            if (SUMMARY_END.fullmatch(normalized) or SUMMARY_HEADING.fullmatch(normalized)
                    or re.search(r"(?:법률|대통령령|고용노동부령)제\d*호$", normalized)):
                break

            if not re.fullmatch(r"-\d+-", normalized):
                section.append(value)

        if section:
            summary = " ".join(section)

            if (24 <= len(summary) <= 3500 and "다음과같이개정한다" not in compact(summary)
                    and not re.search(r"확인하실\s*수|붙임과\s*같이\s*개정", summary)):
                results.append(summary)

    return max(results, key=len, default=None)


def calendar_date(match):
    try:
        return date(*(int(value) for value in match.groups()))
    except ValueError:
        return None


def amendment_instructions(text):
    """별도 요약이 없는 공포문에서는 개정 지시문을 발췌합니다."""

    start = AMENDING_START.search(text)

    if not start:
        return None

    instructions = []
    lines = []

    for raw in text[start.end():].splitlines():
        line = raw.strip()
        label = compact(line)

        if re.match(r"^부칙(?:<|\(|$)", label):
            break

        if AMENDING_UNIT.match(line) and not ARTICLE.match(line):
            instructions.append(" ".join(lines))
            lines = [line]
        elif lines and line and not re.fullmatch(r"-\d+-", label):
            lines.append(line)

    instructions.append(" ".join(lines))
    excerpt = [
        value for value in instructions
        if re.search(r"(?:한다\.|신설한다\.|삭제한다\.)", value) and len(value) <= 700
    ]
    return "\n\n".join(excerpt[:MAX_UNITS]) or None


def version_excerpt(text, target_name):
    """공포일과 일치하는 개정 표시가 붙은 시행본의 문구만 발췌합니다."""

    header = HEADER_VERSION.search(text[:3500])

    if not header or not any(word in header["version"] for word in ("개정", "제정", "폐지")):
        return None

    # 같은 게시물에 다른 법령이 첨부된 경우 공포일만으로 연결하지 않습니다.
    title_context = compact(text[:header.start()])
    target_kind = re.search(r"(시행규칙|시행령)$", compact(target_name))

    if target_kind and target_kind[1] not in title_context:
        return None

    date_match = DATE.search(header["version"])
    day = calendar_date(date_match) if date_match else None

    if day is None:
        return None

    article, current, excerpts = "", "", {}

    for raw in text[header.end():].splitlines():
        line = raw.strip()
        label = compact(line)

        if re.match(r"^부칙(?:<|\(|$)", label):
            break

        if (not label or label in {"법제처", "국가법령정보센터"} or label.isdecimal()
                or label in title_context and len(label) >= 4
                or "법제처" in line and "국가법령정보센터" in line or re.fullmatch(r"-\d+-", label)):
            continue

        heading = ARTICLE.match(line)

        if heading:
            article = compact(heading[1]) + (f"({heading[2]})" if heading[2] else "")
            current = line[heading.end():].strip()
        elif NEW_UNIT.match(line):
            current = line
        else:
            current = f"{current} {line}".strip()

        for note in CHANGE_NOTE.finditer(current):
            dates = [parsed for match in DATE.finditer(note["dates"]) if (parsed := calendar_date(match))]

            if article and dates and max(dates) == day:
                excerpt = CHANGE_NOTE.sub("", current[:note.end()]).strip()

                if excerpt and not re.fullmatch(r"[①-⑳0-9.\s]+", excerpt):
                    if len(excerpt) > 440:
                        sentences = re.split(r"(?<=다\.)\s+", excerpt)
                        excerpt = sentences[0] if len(sentences[0]) <= 440 else f"{excerpt[:440]}…"

                    excerpts.setdefault((article, excerpt), f"{article} — {excerpt}")
                elif note[2]:
                    excerpts.setdefault((article, note[2]), f"{article} — {note[2]}")

        if CHANGE_NOTE.search(current):
            current = ""

    if not excerpts:
        return None

    overview = f"시행본의 {day:%Y.%m.%d.} 개정 표시에서 확인한 내용"
    return "\n\n".join([overview, *list(excerpts.values())[:MAX_UNITS]])


def attachment_text(source, suffix):
    if suffix == ".pdf":
        with pymupdf.open(source) as pdf:
            extracted = "\n".join(page.get_text() for page in pdf)

        if HEADER_VERSION.search(extracted[:3500]):
            return extracted

        return "\n".join(text for text, _ in pdf_layout_sources(source, {
            "attachment_file_id": "", "attachment_source_url": "",
        }))

    if suffix == ".hwpx":
        document = extract_hwpx(source)
        return "\n".join(
            element.get("text") or "" for unit in document["sections"] for element in unit["elements"]
        )

    if suffix == ".hwp":
        with source.open("rb") as stream:
            xml_document = stream.read(5) == b"<?xml"

        if xml_document:
            if source.stat().st_size > 16 * 1024 * 1024:
                return ""

            # 법제처 HWPML에서 선언한 공백 문자만 치환하고 다른 DTD는 허용하지 않습니다.
            data = source.read_bytes()
            data = HWPML_NBSP_DTD.sub(b"", data, count=1).replace(b"&nbsp;", b"&#160;")
            root = ElementTree.fromstring(data, parser=ElementTree.XMLParser(target=XmlBuilder()))

            body = root.find("BODY") if root.tag == "HWPML" else None
            return "\n".join("".join(node.itertext()) for node in body.iter("P")) if body is not None else ""

        return "\n".join(read_hwp_paragraphs(source))

    return ""


def major_changes(root, post, body, target_name):
    summary = substantive_summary(body or "")

    if summary:
        return summary

    excerpts = []

    for attachment in post["attachments"]:
        source = attachment_path(root, post["post_id"], attachment, board="revision")

        if not source.is_file():
            continue

        suffix = attachment_format(source, attachment["filename"])

        if suffix not in {".hwp", ".hwpx", ".pdf"}:
            continue

        verify_attachment(source, attachment["sha256"])

        try:
            original = attachment_text(source, suffix)
        except (ValueError, ElementTree.ParseError, pymupdf.FileDataError):
            continue

        if HEADER_VERSION.search(original[:3500]):
            if excerpt := version_excerpt(original, target_name):
                excerpts.append(excerpt)
        else:
            if summary := substantive_summary(original) or amendment_instructions(original):
                return summary

    return excerpts[0] if excerpts else None
