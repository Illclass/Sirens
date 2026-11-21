"""법령 문서의 공통 제목·본문·표 청킹 도구"""
import re


MAX_SIZE = 1500

ARTICLE = r"제\s*\d+\s*조(?:\s*의\s*\d+)?"
ARTICLE_TITLE = re.compile(rf"^({ARTICLE})\s*(\([^()\n]+\)(?=\s|[①-⑳]|$)|삭제(?=\s*(?:<|$)))")
APPENDIX = re.compile(r"^\[\s*별표\s*\d+(?:\s*의\s*\d+)?\s*\]")
SUPPLEMENT = re.compile(r"^부\s*칙(?:\s*(?:[<〈].*)?)$")
PDF_FOOTER = re.compile(r"^(?:법제처\s+\d+\s+국가법령정보센터|-\s*\d+\s*-)$")


def heading(text, element, source_format, body_size):
    if SUPPLEMENT.fullmatch(text) or APPENDIX.match(text):
        return text

    if source_format == "pdf":
        if re.match(r"^(?:제\s*\d+\s*[편장절관]\s+|[◇◆]\s*개정이유)", text):
            return text
    elif ("\n" not in text and len(text) <= 120 and element.get("bold") is True
          and body_size is not None and (element.get("font_size") or 0) > body_size):
        return text

    return None


def split_text(text, limit):
    """줄과 공백을 우선해 긴 텍스트 분할"""

    while len(text) > limit:
        end = text.rfind("\n", 0, limit + 1)

        if end < 1:
            end = text.rfind(" ", 0, limit + 1)

        if end < 1:
            end = limit

        yield text[:end].strip()
        text = text[end:].lstrip()

    if text:
        yield text


def batches(items, limit):
    """같은 조문·부제목 또는 같은 표 안에서만 묶음 생성"""

    batch = []
    length = 0

    for item in items:
        marker = item.get("marker", "")

        for part in split_text(item["text"], limit - len(marker)):
            if not part:
                continue

            text = marker + part

            if batch and length + len(text) + 1 > limit:
                yield batch
                batch, length = [], 0

            batch.append({**item, "text": text})
            length += len(text) + 1

    if batch:
        yield batch


def iter_tables(element):
    """중첩 표도 자체 ID로 분리"""

    yield element

    for row in element["rows"]:
        for cell in row["cells"]:
            for child in cell.get("elements", []):
                if child["type"] == "table":
                    yield from iter_tables(child)


def table_items(table, location, limit):
    for row in table["rows"]:
        cells = []

        for cell in row["cells"]:
            value = (cell.get("text") or "").strip()

            if cell.get("covered_by") or not value:
                continue

            start = cell["column_index"] + 1
            end = start + (cell.get("col_span") or 1) - 1
            column = str(start) if start == end else f"{start}~{end}"
            cells.append((f"열 {column}: ", value, cell.get("cell_id")))

        if not cells:
            continue

        marker = f"행 {row['row_index'] + 1}: "
        text = " | ".join(label + value for label, value, _ in cells)

        if len(marker) + len(text) <= limit:
            yield {**location, "marker": marker, "text": text,
                   "cell_ids": [key for _, _, key in cells if key]}
            continue

        for label, value, key in cells:
            yield {**location, "marker": marker + label, "text": value,
                   "cell_ids": [key] if key else []}
