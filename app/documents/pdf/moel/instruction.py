"""훈령·예규·고시 PDF의 격자형 표와 좌우 열 읽기 규칙."""
import re
from functools import partial

from ..normalize import merge_paragraphs, top_left_order
from ..structure import PdfLayout, structure_pdf
from .instruction_tables import detect_instruction_tables


RULED_DOCUMENT = PdfLayout(
    detect_tables=detect_instruction_tables,
    order_elements=top_left_order,
    join_paragraphs=partial(merge_paragraphs, gap_ratio=1.05, indent_ratio=1.7,
                            start_markers=("○", "□", "※", "•", "▪", "v (", "- ")),
    heading_ratio=1.3,
    table_overlap=0.6,
)
structure_instruction_pdf = partial(structure_pdf, layout=RULED_DOCUMENT)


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


def comparison_continuations(pages, *, is_footer):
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

        texts = [e for e in page["elements"] if e.get("text") and not is_footer(e["text"].strip())]
        columns = separate_columns(texts, gutter)

        if columns:
            left, right = columns

            if sum(any(abs(a["bbox"][1] - b["bbox"][1]) <= 3 for b in right) for a in left) >= 2:
                result[page["page_number"]] = columns
                continue

        gutter = None

    return result
