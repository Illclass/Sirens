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


def table_items(table, location, limit, *, include_row_context=False):
    anchors = {
        cell["cell_id"]: (row["row_index"], cell)
        for row in table["rows"] for cell in row["cells"]
        if include_row_context and cell.get("cell_id") and not cell.get("covered_by")
    }

    for row in table["rows"]:
        cells = []

        for slot in row["cells"]:
            cell = slot

            if anchor := anchors.get(slot.get("covered_by")):
                source_row, source_cell = anchor

                if source_row < row["row_index"] and source_cell["column_index"] == slot["column_index"]:
                    cell = source_cell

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


def comparison_columns(table):
    """첫 행의 두 표제가 명시된 표에서만 현행·개정안 열 확인"""

    if not table["rows"]:
        return None

    headers = [
        (re.sub(r"[\sㆍ·․]", "", cell.get("text") or ""), cell["column_index"])
        for cell in table["rows"][0]["cells"]
        if not cell.get("covered_by") and cell.get("col_span", 1) == cell.get("row_span", 1) == 1
    ]
    before = [col for label, col in headers if label in {"현행", "개정전"}]
    after = [col for label, col in headers if label in {"개정안", "개정후"}]

    if len(before) == len(after) == 1 and before[0] != after[0]:
        return before[0], after[0]

    return None


def comparison_rows(table, location, limit, columns):
    """Yield each confirmed comparison pair or independently cited cell text."""
    table_id = table.get("source_table_id") or table["element_id"]
    labels = dict(zip(columns or (), ("현행", "개정안")))

    for row in table["rows"][1:] if columns else table["rows"]:
        cells = {cell["column_index"]: cell for cell in row["cells"] if not cell.get("covered_by")}
        sides = []

        for col, label in labels.items():
            cell = cells.get(col, {})
            value = (cell.get("text") or "").strip()

            if value:
                sides.append((label, value, cell))

        row_info = {"source_table_id": table_id, "source_row_index": row["row_index"]}
        paired = "\n".join(f"{label}: {value}" for label, value, _ in sides)

        if (len(sides) == len(cells) == 2 and len(paired) <= limit and all(
                cell.get("cell_id") and cell.get("col_span", 1) == cell.get("row_span", 1) == 1
                for _, _, cell in sides)):
            cell_ids = [cell["cell_id"] for _, _, cell in sides]
            articles = [ARTICLE_TITLE.match(value.splitlines()[0]) for _, value, _ in sides]
            before, after = [re.sub(r"\s+", "", match[1]) if match else None for match in articles]
            yield ({**location, "text": paired, "cell_ids": cell_ids}, "comparison_row",
                   {**row_info, "comparison_status": "paired", "before_article": before, "after_article": after})
        else:
            # 긴 행이나 병합 행은 원본 셀 단위로 보존하고 대응 관계는 붙이지 않음
            for cell in cells.values():
                value = (cell.get("text") or "").strip()

                if value:
                    col = cell["column_index"]
                    label = labels.get(col, f"열 {col + 1}")
                    cell_ids = [cell["cell_id"]] if cell.get("cell_id") else []
                    yield ({**location, "text": value, "marker": f"{label}: ", "cell_ids": cell_ids},
                           "comparison_text", {**row_info, "comparison_status": "unpaired"})
