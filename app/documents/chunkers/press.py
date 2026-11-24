
import hashlib
import json
import re
import uuid

CHUNK_VERSION = "structure-v2"
TARGET_SIZE = 800
MAX_SIZE = 1500


def input_hash(document: dict, metadata: dict) -> str:
    """청킹 입력이 변경됐는지 확인하는 해시"""

    payload = json.dumps(
        {"document": document, "metadata": metadata},
        ensure_ascii=False,
        sort_keys=True,
    )

    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def make_context(metadata: dict, section: str = "") -> str:
    """모든 청크에 붙일 검색용 문서 정보"""

    fields = [
        ("보도자료", metadata.get("title")),
        ("등록일", metadata.get("date")),
        ("내용 구분", section if re.sub(r"\s+", "", section)
         != re.sub(r"\s+", "", metadata.get("title") or "") else ""),
    ]

    return "\n".join(
        f"{name}: {value}"
        for name, value in fields
        if value
    )


def split_long_text(text: str, limit: int) -> list[str]:
    """긴 문단을 문장 경계 우선으로 분할"""

    if limit < 1:
        raise ValueError("청크에 사용할 수 있는 공간이 없습니다.")

    if len(text) <= limit:
        return [text]

    # 문장 종결 기호 뒤의 공백을 기준으로 나눔
    sentences = re.split(r"(?<=[.!?。！？])(?=\s)", text)

    # 문장 자체가 너무 길면 줄바꿈·공백·글자 순으로 분리
    pieces = []

    for sentence in sentences:
        if len(sentence) <= limit:
            pieces.append(sentence)
            continue

        for line in sentence.splitlines(keepends=True):
            if len(line) <= limit:
                pieces.append(line)
                continue

            words = re.findall(r"\S+\s*|\s+", line)
            buffer = ""

            for word in words:
                if len(buffer) + len(word) > limit and buffer:
                    pieces.append(buffer)
                    buffer = ""

                while len(word) > limit:
                    pieces.append(word[:limit])
                    word = word[limit:]

                buffer += word

            if buffer:
                pieces.append(buffer)

    chunks = []
    buffer = ""

    for piece in pieces:
        if len(buffer) + len(piece) > limit and buffer:
            chunks.append(buffer)
            buffer = ""

        buffer += piece

    if buffer:
        chunks.append(buffer)

    # 뒤 청크에 직전 마지막 문장 하나만 겹침
    result = [chunks[0]]

    for current in chunks[1:]:
        previous = result[-1]
        candidates = re.split(
            r"(?<=[.!?。！？])(?=\s)", previous
        )
        overlap = candidates[-1].strip()

        if (
            overlap
            and overlap[-1] in ".!?。！？"
            and len(overlap) <= 200
            and len(overlap) + 1 + len(current) <= limit
        ):
            result.append(overlap + "\n" + current)
        else:
            result.append(current)

    return result


def build_chunk(
    items: list[dict],
    chunk_type: str,
    metadata: dict,
    section: str,
    source_hash: str,
    chunk_index: int = 0,
) -> dict:
    """본문·표 청크를 공통 JSON 구조로 변환"""

    content = "\n".join(item["text"] for item in items)
    context = make_context(metadata, section)

    text = f"{context}\n\n{content}" if context else content

    if len(text) > MAX_SIZE:
        raise ValueError(
            f"청크 길이 초과: {len(text)}자"
        )

    pages = sorted({item["page"] for item in items})
    element_ids = list(dict.fromkeys(
        element_id for item in items
        for element_id in item.get("element_ids", [item["element_id"]])
    ))

    article_id = metadata.get("external_id", "")
    attachment_id = metadata.get("attachment_file_id", "")

    identity = json.dumps(
        [CHUNK_VERSION, article_id, attachment_id, chunk_index, chunk_type,
         pages, element_ids, text],
        ensure_ascii=False,
    )

    chunk_id = str(uuid.uuid5(uuid.NAMESPACE_URL, identity))

    return {
        "chunk_id": chunk_id,
        "chunk_index": chunk_index,
        "chunk_type": chunk_type,
        "content": content,
        "text": text,
        "page_start": pages[0],
        "page_end": pages[-1],
        "page_numbers": pages,
        "source_element_ids": element_ids,
        "external_id": article_id,
        "attachment_file_id": attachment_id,
        "title": metadata.get("title"),
        "date": metadata.get("date"),
        "source_url": metadata.get("source_url"),
        "section": section or None,
        "section_element_ids": list(metadata.get("_section_ids", [])),
        "source_file": metadata.get("_source_file"),
        "pdf_url": metadata.get("_pdf_url"),
        "chunk_version": CHUNK_VERSION,
        "input_hash": source_hash,
    }


def chunk_document(
    document: dict,
    metadata: dict | None = None,
) -> dict:
    """구조화 문서 전체를 본문·표 청크로 변환"""

    metadata = dict(metadata or {})

    metadata.setdefault(
        "external_id", document.get("external_id", "")
    )
    metadata.setdefault(
        "attachment_file_id",
        document.get("attachment_file_id", ""),
    )
    metadata["date"] = metadata.get("date") or metadata.get("published_date")

    source_hash = input_hash(document, metadata)
    metadata["_source_file"] = document.get("source_file")
    metadata["_pdf_url"] = metadata.get("pdf_url") or next(
        (attachment.get("source_url")
         for attachment in metadata.get("attachments", [])
         if str(attachment.get("external_file_key"))
         == str(metadata["attachment_file_id"])), None,
    )
    chunks = []
    excluded_elements = []
    pending = []
    section = ""

    def flush_paragraphs():
        """모아 둔 본문을 청크로 저장"""

        nonlocal pending

        if pending:
            chunks.append(build_chunk(
                pending, "paragraph", metadata,
                section, source_hash, len(chunks),
            ))
            pending = []

    for page in document["pages"]:
        page_number = page["page_number"]
        elements = page["elements"]

        # 첫 페이지에서만 머리말 탐색
        if page_number == 1:
            start_index = find_body_start(
                elements,
                metadata.get("title"),
            )
            elements = elements[start_index:]

        for element in merge_attachment_titles(elements):
            kind = element["type"]
            element_id = element["element_id"]

            if kind == "image":
                # 이미지는 임베딩 대상에서 제외
                continue

            if kind == "table":
                flush_paragraphs()

                prefix = make_context(metadata, section)
                budget = MAX_SIZE - len(prefix) - 2

                for text in split_table(element, budget):
                    chunks.append(build_chunk(
                        [{"text": text,
                          "page": page_number,
                          "element_id": element_id}],
                        "table", metadata, section, source_hash, len(chunks),
                    ))

                continue

            if kind not in ("paragraph", "heading_candidate"):
                continue

            content = element.get("text") or ""

            if not content.strip():
                continue

            role = classify_heading(element, metadata.get("title") or "")

            if role in ("document_title", "attachment_index", "section_title"):
                excluded_elements.append({
                    "page_number": page_number,
                    "element_ids": element.get("source_element_ids", [element_id]),
                    "role": role,
                    "text": content,
                })

            if role in ("document_title", "attachment_index"):
                continue

            if role == "section_title":
                flush_paragraphs()
                section = content.strip()
                metadata["_section_ids"] = element.get(
                    "source_element_ids", [element_id],
                )
                continue

            # 새 붙임의 제목이 불확실하면 이전 절을 넘겨받지 않고 본문 보존
            if re.match(r"^\s*(?:붙\s*임|별\s*첨)\s*\d+(?:\s|[.)])", content):
                flush_paragraphs()
                section = ""
                metadata["_section_ids"] = []

            context = make_context(metadata, section)
            budget = MAX_SIZE - len(context) - 2

            for part in split_long_text(content, budget):
                item = {
                    "text": part,
                    "page": page_number,
                    "element_id": element_id,
                    "element_ids": element.get("source_element_ids", [element_id]),
                }

                pending_length = sum(
                    len(p["text"]) + 1 for p in pending
                )
                candidate_length = (
                    pending_length + len(part) + len(context) + 2
                )

                if (
                    pending
                    and candidate_length > TARGET_SIZE
                ):
                    flush_paragraphs()

                pending.append(item)

                # 긴 문단의 분할 부분은 별도 청크로 유지
                if len(content) > budget:
                    flush_paragraphs()

    flush_paragraphs()

    return {
        "external_id": metadata["external_id"],
        "attachment_file_id": metadata["attachment_file_id"],
        "source_file": metadata["_source_file"],
        "pdf_url": metadata["_pdf_url"],
        "chunk_version": CHUNK_VERSION,
        "input_hash": source_hash,
        "chunk_count": len(chunks),
        "chunks": chunks,
        "excluded_elements": excluded_elements,
    }


def classify_heading(element: dict, document_title: str) -> str:
    """제목·붙임 목차·실제 절 제목을 보수적으로 구분"""

    text = (element.get("text") or "").strip()
    kind = element.get("type")

    if kind not in ("paragraph", "heading_candidate") or not text:
        return "content"

    if (
        kind == "heading_candidate"
        and document_title
        and re.sub(r"\s+", "", text)
        == re.sub(r"\s+", "", document_title)
    ):
        return "document_title"

    lines = [line.strip() for line in re.split(r"\n|\s+/\s+(?=\d)", text) if line.strip()]

    if re.match(r"^붙\s*임", text) and len(lines) > 1:
        entries = [
            re.fullmatch(r"(?:붙\s*임\s*)?(\d+)(?:\s*[.)]\s*|\s+)(.+)", line)
            for line in lines
        ]

        if all(entries) and all(len(line) <= 120 for line in lines):
            numbers = [int(entry.group(1)) for entry in entries]

            if numbers == list(range(numbers[0], numbers[0] + len(numbers))):
                return "attachment_index"

    if len(text) > 120 or "*" in text or re.search(r"[.!?。！？]$", text):
        return "content"

    attachment = re.fullmatch(
        r"(?:붙\s*임|별\s*첨)\s*\d+(?:\s*[.)]\s*|\s+)(.+)", text, re.S,
    )

    if attachment and attachment.group(1).strip():
        if len(lines) == 1 or (
            len(lines) == 2
            and re.fullmatch(r"(?:붙\s*임|별\s*첨)\s*\d+\s*[.)]?", lines[0])
        ):
            return "section_title"

    if (
        kind == "heading_candidate"
        and re.match(r"^(?:[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩIVX]+[.)]|\d+[.)]|[□■])\s*\S", text)
    ):
        return "section_title"

    return "content"


def merge_attachment_titles(elements: list[dict]) -> list[dict]:
    """인접한 붙임 번호와 제목만 묶고 원본 요소는 유지"""

    result = []
    index = 0

    while index < len(elements):
        element = elements[index]
        text = (element.get("text") or "").strip()

        if (
            element.get("type") in ("paragraph", "heading_candidate")
            and re.fullmatch(r"(?:붙\s*임|별\s*첨)\s*\d+\s*[.)]?", text)
            and index + 1 < len(elements)
        ):
            following = elements[index + 1]
            title = (following.get("text") or "").strip()
            nearby = True

            if element.get("bbox") and following.get("bbox"):
                height = max(element["bbox"][3] - element["bbox"][1], 1)
                gap = following["bbox"][1] - element["bbox"][3]
                nearby = -height <= gap <= height * 1.5

            if (
                nearby
                and following.get("type") in ("paragraph", "heading_candidate")
                and (
                    following.get("type") == "heading_candidate"
                    or (element.get("bbox") and following.get("bbox")
                        and abs(following["bbox"][1] - element["bbox"][1]) <= height / 2)
                )
                and title and "\n" not in title and len(text + title) <= 120
                and not title.startswith(("□", "○", "■", "•", "▪", "-", "v (", "붙임", "별첨"))
                and not re.search(r"[.!?。！？]$", title)
            ):
                combined = dict(element)
                combined["text"] = text + " " + title
                combined["source_element_ids"] = [element["element_id"], following["element_id"]]
                result.append(combined)
                index += 2
                continue

        result.append(element)
        index += 1

    return result


def resolve_table_cells(element: dict) -> list[list[str]]:
    """실제 부모 셀의 좌표가 덮는 경우에만 병합 값을 연결"""

    rows = element["rows"]
    values = [[cell.get("text") or "" for cell in row["cells"]] for row in rows]
    count = max((len(row["cells"]) for row in rows), default=0)
    lefts = [
        next((row["cells"][col]["bbox"][0] for row in rows
              if col < len(row["cells"]) and row["cells"][col].get("bbox")), None)
        for col in range(count)
    ]
    tops = [
        min((cell["bbox"][1] for cell in row["cells"] if cell.get("bbox")), default=None)
        for row in rows
    ]
    bounds = element.get("bbox")

    if not bounds:
        return values

    for row_index, row in enumerate(rows):
        bottom = tops[row_index + 1] if row_index + 1 < len(rows) else bounds[3]

        if tops[row_index] is None or bottom is None:
            continue

        for col_index, cell in enumerate(row["cells"]):
            if cell.get("bbox") is not None or cell.get("text") is not None:
                continue

            right = lefts[col_index + 1] if col_index + 1 < count else bounds[2]

            if lefts[col_index] is None or right is None:
                continue

            x = (lefts[col_index] + right) / 2
            y = (tops[row_index] + bottom) / 2

            for parent_row in rows[:row_index + 1]:
                for parent in parent_row["cells"]:
                    bbox = parent.get("bbox")

                    if bbox and bbox[0] <= x < bbox[2] and bbox[1] <= y < bbox[3]:
                        values[row_index][col_index] = parent.get("text") or ""

    return values


def split_table(element: dict, budget: int) -> list[str]:
    """머리행 후보를 반복하고 긴 행은 행·열 표시를 유지해 분할"""

    rows = element["rows"]

    if not rows:
        return []

    values = resolve_table_cells(element)
    texts = [
        f"행 {row['row_index'] + 1}: "
        + " | ".join(f"열 {col + 1}: {value}" for col, value in enumerate(cells))
        for row, cells in zip(rows, values, strict=True)
    ]
    label = f"표 {element['source_table_id']}"
    header_count = 1

    if len(rows) > 1:
        second = rows[1]["cells"]

        if sum(cell.get("bbox") is None for cell in second) > len(second) / 2:
            header_count = 2

    header = element.get("header_candidate") or {}

    if header.get("external") and header.get("names"):
        prefix = label + "\n헤더 후보(미검증): " + " | ".join(name or "" for name in header["names"])
        header_count = 0
    else:
        prefix = label + "\n헤더 후보(미검증)\n" + "\n".join(texts[:header_count])

    # 머리행 자체가 너무 길면 원문 참조를 표시하고 전체 행을 분할 보존
    if len(prefix) > budget / 2:
        prefix = label + "\n헤더가 길어 원문 표 확인 필요"
        header_count = 0

    row_budget = budget - len(prefix) - 1

    if row_budget < 1:
        raise ValueError("표 청크에 사용할 수 있는 공간이 없습니다.")

    parts = []

    for index in range(header_count, len(rows)):
        if len(texts[index]) <= row_budget:
            parts.append(texts[index])
            continue

        for col, value in enumerate(values[index]):
            marker = f"행 {rows[index]['row_index'] + 1}: 열 {col + 1}: "

            for part in split_long_text(value, row_budget - len(marker)):
                parts.append(marker + part)

    chunks = []
    batch = []
    length = len(prefix)

    for part in parts:
        if batch and length + len(part) + 1 > min(TARGET_SIZE, budget):
            chunks.append(prefix + "\n" + "\n".join(batch))
            batch = []
            length = len(prefix)

        batch.append(part)
        length += len(part) + 1

    if batch:
        chunks.append(prefix + "\n" + "\n".join(batch))
    elif not chunks:
        chunks.append(prefix)

    return chunks


def find_body_start(elements: list, title: str | None) -> int:
    """문서 제목을 기준으로 본문 시작 위치 탐색"""

    if not title:
        return 0

    # 공백과 줄바꿈 차이를 제거하여 제목 비교
    normalized_title = re.sub(r"\s+", "", title)

    for index, element in enumerate(elements):
        if element["type"] != "heading_candidate":
            continue

        text = re.sub(
            r"\s+", "", element.get("text") or ""
        )

        if text == normalized_title:
            return index

    # 제목을 확실하게 찾지 못하면 삭제하지 않음
    return 0
