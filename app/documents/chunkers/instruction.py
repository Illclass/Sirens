"""훈령·예규·고시의 조문, 개정 지시, 서식 및 표 청킹."""
import hashlib
import json
import re
import uuid
from collections import Counter

from app.documents.pdf.moel.instruction import comparison_continuations, landscape_reading_order
from app.documents.instruction_legacy import chunk_legacy
from .instruction_layout import delegation_table_header
from .legal import (
    ARTICLE, MAX_SIZE, PDF_FOOTER, batches, comparison_columns, comparison_rows,
    heading, iter_tables, table_items,
)


CHUNK_VERSION = "instruction-v1"
LAYOUT_CHUNK_VERSION = "instruction-v2"
ARTICLE_HEADING = re.compile(rf"^({ARTICLE})\s*(\((?:[^()\n]|\([^()\n]*\))+\)|삭제(?=\s*(?:[<〈]|$)))")
SUBDIVISION = r"(?:제\s*\d+\s*[항호](?:\s*의\s*\d+)?|[가-하]\s*목)"
ANNEX_NAME = r"(?:별표(?:\s*\d+(?:\s*의\s*\d+)?)?|별지\s*제?\s*\d+(?:\s*의\s*\d+)?\s*호\s*서식)"
CHANGE_ACTION = (r"(?:\s*중(?=\s|[“\"‘「])|\s*[을를에]\s*(?:각각\s*)?"
                 r"(?:다음과\s*같이|삭제|신설|\S{1,16}(?:으로|로)\s*하고))")
AMENDMENT = re.compile(
    rf"^(?:제\s*\d+\s*[편장절관]에\s*)?(?P<target>(?P<article>{ARTICLE})"
    rf"(?:\s*{SUBDIVISION})*(?:\s*(?:부터|및|또는|내지|[ㆍ·,])\s*"
    rf"(?:(?:같은\s*조\s*)?{SUBDIVISION}|{ARTICLE}(?:\s*{SUBDIVISION})*))*"
    rf"(?:\s*까지)?(?:\s*(?:각\s*[호목]\s*외의\s*부분|본문|단서))?"
    rf"(?:에\s*(?:{SUBDIVISION}|{ARTICLE}))?){CHANGE_ACTION}"
)
ANNEX_AMENDMENT = re.compile(rf"^(?P<target>{ANNEX_NAME}(?:\s*{SUBDIVISION})*){CHANGE_ACTION}")
BRACKETED_ANNEX = re.compile(rf"^[\[［【〔<〈]\s*({ANNEX_NAME})\s*[\]］】〕>〉]")
MARKED_ANNEX = re.compile(rf"^[■□◆◇]\s*.{{0,100}}?[\[［【〔<〈]\s*({ANNEX_NAME})\s*[\]］】〕>〉]")
PLAIN_ANNEX = re.compile(rf"^({ANNEX_NAME})(?:\s*[<〈].*[>〉])?$")
CHAPTER = re.compile(r"^제\s*\d+\s*[편장절관]\s+\S")
COMPARISON = re.compile(r"^신\s*[ㆍ·․]?\s*구\s*조문\s*대비표$")


def annex_label(text):
    match = BRACKETED_ANNEX.match(text) or MARKED_ANNEX.match(text) or PLAIN_ANNEX.fullmatch(text)
    return " ".join(match[1].split()) if match else None


def chunk_document(document, metadata=None):
    metadata = metadata or {}
    source_format = document["source_format"]

    if source_format in {"hwp", "xlsx"}:
        return chunk_legacy(document)

    units = document[{"pdf": "pages", "hwpx": "sections"}[source_format]]
    table_headers, page_orders, continuation_columns = {}, {}, {}

    if source_format == "hwpx":
        table_headers = {table["element_id"]: header for unit in units for element in unit["elements"]
                         if element["type"] == "table" for table in iter_tables(element)
                         if (header := delegation_table_header(table))}
    else:
        page_orders = {page["page_number"]: order for page in units
                       if (order := landscape_reading_order(page))}
        continuation_columns = comparison_continuations(units, is_footer=PDF_FOOTER.fullmatch)

    version = LAYOUT_CHUNK_VERSION if table_headers or page_orders or continuation_columns else CHUNK_VERSION
    payload = json.dumps([version, document, metadata], ensure_ascii=False, sort_keys=True)
    input_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    fields = {
        "source_file": document["source_file"], "source_format": source_format,
        "source_sha256": document["source_sha256"], "source_url": document["source_url"],
        "attachment_source_url": document["attachment_source_url"],
        "external_id": document["external_id"], "attachment_file_id": document["attachment_file_id"],
        "chunk_version": version, "input_hash": input_hash,
    }
    title = metadata.get("title") or document["title"]
    sizes = Counter(
        element["font_size"] for unit in units for element in unit["elements"]
        if element["type"] == "paragraph" and element.get("bold") is False and element.get("font_size")
    )
    body_size = sizes.most_common(1)[0][0] if sizes else None
    chunks, pending = [], []
    section, section_id, article, article_label, amendment_target = None, None, None, None, None

    def context(extra=None):
        return "\n".join(dict.fromkeys(str(value)[:200] for value in
                                      (title, section, article_label, extra) if value))

    def emit(items, kind, *, context_label=None, header_ids=(), **details):
        prefix = context(context_label)

        for batch in batches(items, MAX_SIZE - len(prefix) - 2):
            index = len(chunks)
            content = "\n".join(item["text"] for item in batch)
            pages = sorted({item["page"] for item in batch if item["page"] is not None})
            chunks.append({
                **fields, **details, "chunk_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{input_hash}:{index}")),
                "chunk_index": index, "chunk_type": kind, "content": content,
                "text": f"{prefix}\n\n{content}" if prefix else content, "title": title,
                "date": metadata.get("registered_at", document["registered_at"]),
                "section": section, "article": article, "amendment_target": amendment_target,
                "page_start": pages[0] if pages else None, "page_end": pages[-1] if pages else None,
                "page_numbers": pages,
                "source_sections": list(dict.fromkeys(item["source_section"] for item in batch
                                                      if item["source_section"] is not None)),
                "source_section_indices": list(dict.fromkeys(item["section_index"] for item in batch
                                                             if item["section_index"] is not None)),
                "source_element_ids": list(dict.fromkeys(item["element_id"] for item in batch)),
                "section_element_ids": [section_id] if section_id else [],
                "source_cell_ids": list(dict.fromkeys([
                    *header_ids, *(key for item in batch for key in item.get("cell_ids", [])),
                ])),
            })

    def flush():
        kind = "amendment" if amendment_target else "article" if article else "body"
        emit(pending, kind)
        pending.clear()

    def start_section(label, element_id):
        nonlocal section, section_id, article, article_label, amendment_target
        flush()
        section, section_id = label, element_id
        article, article_label, amendment_target = None, None, None

    def emit_table(table, location):
        location = {**location, "element_id": table["element_id"]}
        cols = comparison_columns(table) if source_format == "hwpx" else None
        limit = MAX_SIZE - len(context()) - 2

        if cols or section and COMPARISON.fullmatch(section):
            for item, kind, details in comparison_rows(table, location, limit, cols):
                emit([item], kind, **details)

            return

        header, header_ids = table_headers.get(table["element_id"], (None, ()))

        if source_format == "pdf" and table["rows"]:
            cells = [cell for cell in table["rows"][0]["cells"] if cell.get("text")]

            if len(cells) >= 2 and any(cell.get("col_span", 1) > 1 for cell in cells):
                header = " | ".join(cell["text"].replace("\n", " ") for cell in cells)
                header_ids = tuple(cell["cell_id"] for cell in cells if cell.get("cell_id"))

        limit = MAX_SIZE - len(context(header)) - 2
        items = table_items(table, location, limit, include_row_context=source_format == "pdf")
        emit(items, "table", context_label=header, header_ids=header_ids,
             source_table_id=table.get("source_table_id") or table["element_id"])

    for unit in units:
        page = unit.get("page_number")

        if page in continuation_columns and section and COMPARISON.fullmatch(section):
            flush()

            for side, elements in zip(("현행", "개정안"), continuation_columns[page]):
                emit([
                    {"element_id": element["element_id"], "page": page, "section_index": None,
                     "source_section": None, "text": line.strip()}
                    for element in elements for line in element["text"].splitlines() if line.strip()
                ], "comparison_text", context_label=side, comparison_status="unpaired", comparison_side=side)

            continue

        for element in page_orders.get(page, unit["elements"]):
            location = {
                "element_id": element["element_id"], "page": unit.get("page_number"),
                "section_index": unit.get("section_index"), "source_section": unit.get("source_section"),
            }

            if element["type"] == "table":
                flush()

                for row in element["rows"][:1]:
                    for cell in row["cells"]:
                        text = (cell.get("text") or "").strip()

                        if text and (label := annex_label(text.splitlines()[0])):
                            start_section(label, element["element_id"])
                            break

                for table in iter_tables(element):
                    emit_table(table, location)

                continue

            if element["type"] not in {"paragraph", "heading_candidate"}:
                continue

            text = element.get("text") or ""

            for line in text.splitlines():
                line = line.strip()

                if not line or (source_format == "pdf" and PDF_FOOTER.fullmatch(line)):
                    continue

                direction = AMENDMENT.match(line) or ANNEX_AMENDMENT.match(line)
                provision = ARTICLE_HEADING.match(line)

                if direction:
                    flush()
                    number = direction.groupdict().get("article")
                    article = re.sub(r"\s+", "", number) if number else None
                    amendment_target = direction["target"]
                    article_label = amendment_target
                elif provision:
                    number = re.sub(r"\s+", "", provision[1])

                    if not amendment_target or article != number:
                        flush()
                        article, article_label, amendment_target = number, number + provision[2], None
                elif (label := annex_label(line)) or COMPARISON.fullmatch(line) or CHAPTER.match(line):
                    start_section(label or line, element["element_id"])
                elif label := heading(line, element if line == text.strip() else {},
                                      source_format, body_size if article is None else None):
                    start_section(label, element["element_id"])

                pending.append({**location, "text": line})

    flush()
    return {**fields, "chunk_count": len(chunks), "chunks": chunks}
