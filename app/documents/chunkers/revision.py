"""제·개정 법령의 조문·부제목·표 청킹"""
import hashlib
import json
import re
import uuid
from collections import Counter

from app.documents.chunkers.legal import (
    ARTICLE, ARTICLE_TITLE, MAX_SIZE, PDF_FOOTER, batches, heading, iter_tables, table_items,
)


CHUNK_VERSION = "revision-v1"
AMENDMENT = re.compile(
    rf"^(?:제\s*\d+\s*[장절]에\s+)?({ARTICLE})(?:\s*제\s*\d+\s*[항호])*"
    r"(?:\s*각\s*호\s*외의\s*부분|\s*본문|\s*단서)?"
    r"(?:[을를]\s+(?:삭제한다|다음과\s*같이)|\s+중\s+)"
)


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
