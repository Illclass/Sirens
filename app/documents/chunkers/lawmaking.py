"""입법·행정예고의 첨부 역할별 청킹"""
import hashlib
import json
import re
import uuid
from collections import Counter

from app.documents.chunkers.legal import (
    APPENDIX, ARTICLE, ARTICLE_TITLE, MAX_SIZE, PDF_FOOTER, SUPPLEMENT, batches,
    heading, iter_tables, table_items,
)


CHUNK_VERSION = "lawmaking-v1"
NOTICE_HEADINGS = {
    "개정이유", "제정이유", "제개정이유", "주요내용", "개정이유및주요내용", "제정이유및주요내용",
    "제개정이유및주요내용", "의견제출", "의견제출방법", "제출의견", "참고사항", "그밖의사항",
}
AMENDMENT = re.compile(
    rf"^({ARTICLE})(?:\s*제\s*\d+\s*[항호])*"
    r"(?:\s*각\s*호\s*외의\s*부분|\s*본문|\s*단서)?"
    r"(?:\s*중(?=\s|[“\"「])|\s*[을를]\s*(?:삭제|다음과\s*같이))"
)
FORM = re.compile(r"^((?:별표|별지)\s*제?\s*\d+(?:\s*의\s*\d+)?(?:\s*호)?(?:\s*서식)?)"
                  r"(?:\s*제\s*\d+\s*호)?\s*[중을를]")
REASON = re.compile(rf"^[0-9]+\.\s*.+?\(\s*안\s*({ARTICLE})")
NOTICE_DATE = r"([0-9]{4})[년.]([0-9]{1,2})[월.]([0-9]{1,2})(?:[일.]|(?![0-9]))"
DEADLINE_DAY = re.compile(NOTICE_DATE)


def compact(text):
    return re.sub(r"[\sㆍ·․]", "", text)


def comparison_columns(table):
    """첫 행의 두 표제가 명시된 표에서만 현행·개정안 열 확인"""

    if not table["rows"]:
        return None

    headers = [
        (compact(cell.get("text") or ""), cell["column_index"])
        for cell in table["rows"][0]["cells"]
        if not cell.get("covered_by") and cell.get("col_span", 1) == cell.get("row_span", 1) == 1
    ]
    before = [col for label, col in headers if label in {"현행", "개정전"}]
    after = [col for label, col in headers if label in {"개정안", "개정후"}]

    if len(before) == len(after) == 1 and before[0] != after[0]:
        return before[0], after[0]

    return None


def chunk_document(document, notice, attachment):
    source_format = document["source_format"]
    if source_format not in {"pdf", "hwpx"}:
        raise ValueError("PDF 또는 HWPX 구조화 결과가 필요합니다.")

    if (notice["post_id"] != document["external_id"]
            or notice["source_url"] != document["source_url"]
            or attachment["attachment_file_id"] != document["attachment_file_id"]
            or attachment["source_url"] != document["attachment_source_url"]):
        raise ValueError("예고 정보와 구조화 파일의 출처가 다릅니다.")

    payload = json.dumps([CHUNK_VERSION, document, notice, attachment], ensure_ascii=False, sort_keys=True)
    input_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    ids = {
        "external_id": document["external_id"], "attachment_file_id": document["attachment_file_id"],
        "source_url": document["source_url"], "attachment_source_url": document["attachment_source_url"],
        "source_file": document["source_file"], "source_sha256": document["source_sha256"],
        "notice_kind": notice["notice_kind"], "notice_number": notice.get("notice_number"),
        "chunk_version": CHUNK_VERSION, "input_hash": input_hash,
    }
    roles = attachment["roles"]
    role = next((item for item in ("notice", "draft", "reasons", "comparison") if item in roles), "unknown")
    units = document["pages"] if source_format == "pdf" else document["sections"]
    sizes = Counter(
        element["font_size"] for unit in units for element in unit["elements"]
        if element["type"] == "paragraph" and element.get("bold") is False and element.get("font_size")
    )
    body_size = sizes.most_common(1)[0][0] if sizes else None
    section = article = None
    chunks, pending = [], []

    def chunk_context():
        return "\n".join(dict.fromkeys(str(item)[:200] for item in (
            notice["title"], notice.get("notice_number"), section, article,
        ) if item))

    def emit(items, kind, **extra):
        context = chunk_context()
        limit = MAX_SIZE - len(context) - 2

        for batch in batches(items, limit):
            content = "\n".join(item["text"] for item in batch)
            pages = sorted({item["page"] for item in batch if item["page"] is not None})
            elements = list(dict.fromkeys(item["element_id"] for item in batch))
            index = len(chunks)
            evidence = []
            if notice.get("opinion_deadline_sources"):
                for item in batch:
                    days = {f"{year}-{int(month):02}-{int(day):02}" for year, month, day
                            in DEADLINE_DAY.findall(compact(item["text"]))}
                    evidence.extend(
                        source for source in notice.get("opinion_deadline_sources", [])
                        if source.get("attachment_file_id") == document["attachment_file_id"]
                        and source.get("element_id") == item["element_id"] and source.get("date") in days
                        and source not in evidence
                    )
            chunks.append({
                **ids, "chunk_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{input_hash}:{index}")),
                "chunk_index": index, "chunk_type": kind, "attachment_role": role,
                "content": content, "text": f"{context}\n\n{content}", "section": section, "article": article,
                "page_start": pages[0] if pages else None, "page_end": pages[-1] if pages else None,
                "page_numbers": pages,
                "source_sections": list(dict.fromkeys(
                    item["source_section"] for item in batch if item["source_section"]
                )),
                "source_element_ids": elements,
                "source_cell_ids": list(dict.fromkeys(key for item in batch for key in item.get("cell_ids", []))),
                "opinion_deadline": notice.get("opinion_deadline") if any(
                    source.get("date") == notice.get("opinion_deadline") for source in evidence
                ) else None,
                "opinion_deadline_time": notice.get("opinion_deadline_time") if any(
                    source.get("time") == notice.get("opinion_deadline_time") for source in evidence
                ) else None,
                "opinion_deadline_sources": evidence,
                **extra,
            })

    def flush():
        if role == "comparison":
            emit(pending, "comparison_text", comparison_status="unpaired")
        else:
            emit(pending, "article" if article else "body")

        pending.clear()

    def emit_table(table, location):
        table_id = table.get("source_table_id") or table["element_id"]
        location = {**location, "element_id": table["element_id"]}
        columns = comparison_columns(table) if role == "comparison" and source_format == "hwpx" else None
        labels = dict(zip(columns or (), ("현행", "개정안")))
        limit = MAX_SIZE - len(chunk_context()) - 2

        if role != "comparison":
            emit(table_items(table, location, limit), "table", source_table_id=table_id)
            return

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
                before, after = [compact(match[1]) if match else None for match in articles]
                emit([{**location, "text": paired, "cell_ids": cell_ids}], "comparison_row",
                     comparison_status="paired", before_article=before, after_article=after, **row_info)
            else:
                # 긴 행이나 병합 행은 원본 셀 단위로 보존하고 대응 관계는 붙이지 않음
                for cell in cells.values():
                    value = (cell.get("text") or "").strip()
                    if value:
                        col = cell["column_index"]
                        label = labels.get(col, f"열 {col + 1}")
                        cell_ids = [cell["cell_id"]] if cell.get("cell_id") else []
                        emit([{**location, "text": value, "marker": f"{label}: ", "cell_ids": cell_ids}],
                             "comparison_text", comparison_status="unpaired", **row_info)

    for unit in units:
        if role == "comparison" and source_format == "pdf":
            flush()

        for element in unit["elements"]:
            location = {"element_id": element["element_id"], "page": unit.get("page_number"),
                        "source_section": unit.get("source_section")}
            if element["type"] == "table":
                flush()
                for table in iter_tables(element):
                    emit_table(table, location)
                continue

            if element["type"] not in {"paragraph", "heading_candidate"}:
                continue

            for line in (element.get("text") or "").splitlines():
                line = line.strip()
                if not line or (source_format == "pdf" and PDF_FOOTER.fullmatch(line)):
                    continue

                label = compact(re.sub(r"^\s*[0-9]+[.)]\s*", "", line))
                if label == "신구조문대비표" and "comparison" in roles:
                    flush()
                    role, section, article = "comparison", line, None
                elif role == "notice" and label in NOTICE_HEADINGS:
                    flush()
                    section = line
                elif role == "draft":
                    match = ARTICLE_TITLE.match(line) or AMENDMENT.match(line)
                    if match:
                        number = compact(match[1])
                        if number != article:
                            flush()
                            article = number
                    elif form := FORM.match(line):
                        flush()
                        section, article = form[1], None
                    elif (SUPPLEMENT.fullmatch(line) or APPENDIX.match(line)
                          or re.match(r"^제\s*[0-9]+\s*[편장절관]\s+", line)
                          or (article is None and line == element["text"].strip()
                              and heading(line, element, source_format, body_size))
                          or (element["type"] == "heading_candidate" and len(line) <= 100)):
                        flush()
                        section, article = line, None
                elif role == "reasons":
                    match = REASON.match(line)
                    if match:
                        flush()
                        section, article = line, compact(match[1])

                pending.append({**location, "text": line})

    flush()

    return {**ids, "source_format": source_format, "roles": roles,
            "chunk_count": len(chunks), "chunks": chunks}
