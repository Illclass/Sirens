"""보도자료 본문에서 공식 첨부로 확인한 기호만 복구"""
import re
import unicodedata
from pathlib import Path

import pymupdf

from app.documents.hwp_text import read_hwp_paragraphs
from app.documents.hwpx import extract_hwpx


PLACEHOLDER = re.compile(r"[？�]")
NUMBER_SYMBOLS = "❶❷❸❹❺❻❼❽❾❿➊➋➌➍➎➏➐➑➒➓"


def compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", text))


def restore_symbols(body, source_texts):
    """좌우 문구가 일치하고 첨부에서 같은 기호가 확인되는 위치를 교정합니다."""

    if not body or not PLACEHOLDER.search(body):
        return body

    references = [compact(text) for text in source_texts if text]
    parts = []
    end = 0

    for match in PLACEHOLDER.finditer(body):
        start = match.start()
        before = compact(body[end:start])[-18:]
        after = compact(PLACEHOLDER.split(body[match.end():], maxsplit=1)[0])[:18]
        replacement = match[0]

        for width in (18, 12, 8):
            if min(len(before), len(after)) < 8:
                break

            pattern = re.compile(re.escape(before[-width:]) + r"(.)" + re.escape(after[:width]))
            values = {hit[1] for text in references for hit in pattern.finditer(text)}

            if values:
                if len(values) == 1:
                    symbol = next(iter(values))

                    if symbol not in "?？�" and (
                        unicodedata.category(symbol)[0] in "PS" or symbol in NUMBER_SYMBOLS
                    ):
                        replacement = symbol

                break

        parts.extend((body[end:start], replacement))
        end = match.end()

    return "".join(parts) + body[end:]


def attachment_text(path):
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        with pymupdf.open(path) as document:
            return "\n".join(page.get_text(sort=True) for page in document)

    if suffix == ".hwpx":
        document = extract_hwpx(path)
        return "\n".join(
            element.get("text") or "" for section in document["sections"] for element in section["elements"]
        )

    if suffix == ".hwp":
        return "\n".join(read_hwp_paragraphs(path))

    return ""


def restore_from_attachments(body, attachments):
    if not body or not PLACEHOLDER.search(body):
        return body

    def references():
        for attachment in attachments:
            path = attachment.get("local_path")

            if not path:
                continue

            try:
                yield attachment_text(Path(path))
            except (OSError, ValueError, pymupdf.FileDataError):
                continue

    return restore_symbols(body, references())
