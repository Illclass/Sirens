"""제·개정 법령의 조문·부제목·표 청킹"""
import hashlib
import json
import re
import uuid
from collections import Counter


CHUNK_VERSION = "revision-v1"
MAX_SIZE = 1500

ARTICLE = r"제\s*\d+\s*조(?:\s*의\s*\d+)?"
ARTICLE_TITLE = re.compile(rf"^({ARTICLE})\s*(\([^()\n]+\)(?=\s|[①-⑳]|$)|삭제(?=\s*(?:<|$)))")
AMENDMENT = re.compile(
    rf"^(?:제\s*\d+\s*[장절]에\s+)?({ARTICLE})(?:\s*제\s*\d+\s*[항호])*"
    r"(?:\s*각\s*호\s*외의\s*부분|\s*본문|\s*단서)?"
    r"(?:[을를]\s+(?:삭제한다|다음과\s*같이)|\s+중\s+)"
)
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


def chunk_document(document: dict, metadata: dict | None = None) -> dict:
    """정규화 PDF 또는 추출 HWPX를 출처가 있는 청크로 변환"""

    metadata = metadata or {}
    source_format = document.get("source_format") or ("pdf" if "pages" in document else "hwpx")

    if source_format not in {"pdf", "hwpx"}:
        raise ValueError(f"지원하지 않는 문서 형식: {source_format}")

    units = document["pages" if source_format == "pdf" else "sections"]
    payload = json.dumps([CHUNK_VERSION, document, metadata], ensure_ascii=False, sort_keys=True)
    input_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    title = metadata.get("title")
    external_id = metadata.get("external_id", document.get("external_id"))
    attachment_id = metadata.get("attachment_file_id", document.get("attachment_file_id"))
    source_url = metadata.get("source_url") or document.get("source_url")
    sizes = Counter(
        e["font_size"] for unit in units for e in unit["elements"]
        if e["type"] == "paragraph" and e.get("bold") is False and e.get("font_size")
    )
    body_size = sizes.most_common(1)[0][0] if sizes else None
    first_pdf_title = next(
        (e["text"].strip() for e in units[0]["elements"] if e.get("text")), ""
    ) if source_format == "pdf" and units else ""
    chunks = []
    pending = []
    section, article, article_label, section_id = None, None, None, None

    def emit(items, kind, table=None, location=None):
        table_id = (table.get("source_table_id") or table["element_id"]) if table is not None else None
        fields = [title, section, article_label, f"표 {table_id}" if table_id else None]
        context = "\n".join(dict.fromkeys(str(value)[:200] for value in fields if value))
        limit = MAX_SIZE - (len(context) + 2 if context else 0)

        if table is not None:
            items = table_items(table, location, limit)

        for batch in batches(items, limit):
            content = "\n".join(item["text"] for item in batch)
            pages = sorted({item["page"] for item in batch if item["page"] is not None})
            sections = list(dict.fromkeys(
                item["source_section"] for item in batch if item["source_section"] is not None
            ))
            section_indices = list(dict.fromkeys(
                item["section_index"] for item in batch if item["section_index"] is not None
            ))
            index = len(chunks)
            chunks.append({
                "chunk_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{input_hash}:{index}")),
                "chunk_index": index,
                "chunk_type": kind,
                "content": content,
                "text": f"{context}\n\n{content}" if context else content,
                "section": section,
                "article": article,
                "page_start": pages[0] if pages else None,
                "page_end": pages[-1] if pages else None,
                "page_numbers": pages,
                "source_sections": sections,
                "source_section_indices": section_indices,
                "source_element_ids": list(dict.fromkeys(item["element_id"] for item in batch)),
                "section_element_ids": [section_id] if section_id else [],
                "source_table_id": table_id,
                "source_cell_ids": list(dict.fromkeys(
                    key for item in batch for key in item.get("cell_ids", [])
                )),
                "source_file": document.get("source_file"),
                "source_url": source_url,
                "external_id": external_id,
                "attachment_file_id": attachment_id,
                "title": title,
                "date": metadata.get("date") or metadata.get("registered_at"),
                "chunk_version": CHUNK_VERSION,
                "input_hash": input_hash,
            })

    def flush():
        emit(pending, "article" if article else "body")
        pending.clear()

    for unit_index, unit in enumerate(units):
        first_text = True

        for element in unit["elements"]:
            location = {
                "element_id": element["element_id"],
                "page": unit.get("page_number"),
                "section_index": unit.get("section_index"),
                "source_section": unit.get("source_section"),
            }

            if element["type"] == "table":
                flush()

                for table in iter_tables(element):
                    table_location = {**location, "element_id": table["element_id"]}
                    emit([], "table", table, table_location)

                continue

            text = (element.get("text") or "").strip()

            if element["type"] not in {"paragraph", "heading_candidate"} or not text:
                continue

            if source_format == "pdf":
                is_running_title = (first_text and unit_index and "\n" not in text
                                    and text in (title, first_pdf_title) and not ARTICLE_TITLE.match(text))
                first_text = False

                if is_running_title:
                    continue

            lines = text.splitlines() if source_format == "pdf" else [text]

            for line in lines:
                line = line.strip()

                if not line or (source_format == "pdf" and PDF_FOOTER.fullmatch(line)):
                    continue

                label = heading(line, element, source_format, body_size)

                if label:
                    flush()
                    section, section_id = label, element["element_id"]
                    article, article_label = None, None
                elif source_format == "pdf":
                    article_title = ARTICLE_TITLE.match(line)
                    match = article_title or AMENDMENT.match(line)

                    if match:
                        number = re.sub(r"\s+", "", match[1])

                        if number != article:
                            flush()
                            article, article_label = number, number

                        if article_title:
                            article_label = number + article_title[2]

                pending.append({**location, "text": line})

    flush()

    return {
        "source_file": document.get("source_file"),
        "source_format": source_format,
        "source_sha256": document.get("source_sha256"),
        "source_url": source_url,
        "external_id": external_id,
        "attachment_file_id": attachment_id,
        "chunk_version": CHUNK_VERSION,
        "input_hash": input_hash,
        "chunk_count": len(chunks),
        "chunks": chunks,
    }
