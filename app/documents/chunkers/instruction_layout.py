"""훈령·예규·고시에서 확인한 표와 PDF 지면의 읽기 규칙."""
import re

from .legal import PDF_FOOTER


def delegation_table_header(table):
    rows = table["rows"][:2]
    if len(rows) != 2 or not any(
        re.sub(r"\s+", "", cell.get("text") or "") == "위임전결권자"
        and cell.get("col_span", 1) > 1 for cell in rows[0]["cells"]
    ):
        return None

    labels, cell_ids = [], []
    for row in rows:
        for cell in row["cells"]:
            text = " ".join((cell.get("text") or "").split())
            if not text or cell.get("covered_by"):
                continue
            first = cell["column_index"] + 1
            last = first + cell.get("col_span", 1) - 1
            column = f"{first}~{last}" if first != last else str(first)
            labels.append(f"열 {column}: {text}")
            cell_ids.append(cell["cell_id"])
    return " | ".join(labels), cell_ids


def separate_columns(elements, gutter):
    left, right = [], []
    for element in elements:
        start, _, end, _ = element["bbox"]
        if end <= gutter:
            left.append(element)
        elif start >= gutter:
            right.append(element)
        else:
            return None
    return (left, right) if left and right else None


def landscape_reading_order(page):
    if page.get("width", 0) < 1.15 * page.get("height", 1):
        return None
    elements = [e for e in page["elements"] if e.get("text") or e["type"] == "table"]
    columns = separate_columns(elements, page["width"] / 2)
    if not columns or not any(e["type"] == "table" for e in elements):
        return None
    left, right = columns
    if not any(max(a["bbox"][1], b["bbox"][1]) < min(a["bbox"][3], b["bbox"][3])
               for a in left for b in right):
        return None
    return [*left, *right]


def comparison_gutter(table):
    if not table["rows"]:
        return None
    headers = {re.sub(r"\s+", "", cell.get("text") or ""): cell["bbox"]
               for cell in table["rows"][0]["cells"] if cell.get("bbox")}
    before = headers.get("현행") or headers.get("개정전")
    after = headers.get("개정안") or headers.get("개정후")
    if before and after and before[0] < after[0] and abs(before[2] - after[0]) <= 3:
        return (before[2] + after[0]) / 2
    return None


def comparison_continuations(pages):
    """Use a confirmed table divider on consecutive pages with parallel text columns."""
    result = {}
    gutter = None
    dimensions = None
    for page in pages:
        size = page.get("width"), page.get("height")
        if size != dimensions:
            gutter = None
        dimensions = size
        tables = [e for e in page["elements"] if e["type"] == "table"]
        if tables:
            dividers = [x for table in tables if (x := comparison_gutter(table)) is not None]
            if len(dividers) == 1:
                gutter = dividers[0]
            elif gutter is not None and not any(t["bbox"][0] < gutter < t["bbox"][2] for t in tables):
                gutter = None
            continue
        if gutter is None:
            continue

        texts = [e for e in page["elements"] if e.get("text") and not PDF_FOOTER.fullmatch(e["text"].strip())]
        columns = separate_columns(texts, gutter)
        if columns:
            left, right = columns
            if sum(any(abs(a["bbox"][1] - b["bbox"][1]) <= 3 for b in right) for a in left) >= 2:
                result[page["page_number"]] = columns
                continue
        gutter = None
    return result
