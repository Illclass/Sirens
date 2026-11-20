
from copy import deepcopy


def overlap_ratio(bbox1: list, bbox2: list) -> float:
    """첫 번째 영역 중 두 번째 영역과 겹치는 비율"""

    x0 = max(bbox1[0], bbox2[0])
    y0 = max(bbox1[1], bbox2[1])
    x1 = min(bbox1[2], bbox2[2])
    y1 = min(bbox1[3], bbox2[3])

    intersection = max(0, x1 - x0) * max(0, y1 - y0)

    area = max(0, bbox1[2] - bbox1[0]) * max(
        0, bbox1[3] - bbox1[1]
    )

    return intersection / area if area else 0.0


def find_containing_table(
    bbox: list, tables: list, threshold: float = 0.6
) -> str | None:
    """텍스트 줄이 표 영역에 포함되는지 판단"""

    best_table_id = None
    best_ratio = threshold

    for table in tables:
        ratio = overlap_ratio(bbox, table["bbox"])

        if "rows" in table:
            ratio = sum(
                overlap_ratio(bbox, cell["bbox"])
                for row in table["rows"]
                for cell in row["cells"]
                if cell["bbox"] is not None
            )

        if ratio >= best_ratio:
            best_ratio = ratio
            best_table_id = table["table_id"]

    return best_table_id


def normalize_page(page_data: dict) -> dict:
    """페이지의 제목·문단·표·이미지를 공통 구조로 통합"""

    page_number = page_data["page_number"]
    blocks = page_data["blocks"]
    tables = page_data.get("tables", [])
    headings = page_data.get("headings", [])

    elements = []
    table_text_links = []
    remaining_lines = {}

    # 1. 표 영역과 겹치는 텍스트 줄 분리
    for block in blocks:
        block_id = block["block_id"]
        remaining_lines[block_id] = []

        for line_index, line in enumerate(block["lines"]):
            table_id = find_containing_table(
                line["bbox"], tables
            )

            if table_id is not None:
                table_text_links.append({
                    "block_id": block_id,
                    "line_index": line_index,
                    "table_id": table_id,
                    "text": line["text"],
                })
            else:
                remaining_lines[block_id].append((line_index, line))

    # 2. 병합된 제목 생성
    used_lines = set()

    for heading in headings:
        block_ids = heading["block_ids"]

        # 표에 포함된 줄은 제목 병합에서 제외
        if any(
            line_index not in {
                index for index, _ in remaining_lines[block_id]
            }
            for block_id, line_index in heading["line_refs"]
        ):
            continue

        elements.append({
            "type": "heading_candidate",
            "text": heading["text"],
            "bbox": deepcopy(heading["bbox"]),
            "source_block_ids": list(block_ids),
        })

        used_lines.update(heading["line_refs"])

    # 3. 일반 문단 생성
    for block in blocks:
        block_id = block["block_id"]

        line_groups = []
        previous_index = None

        for line_index, line in remaining_lines[block_id]:
            if (block_id, line_index) in used_lines:
                continue

            if previous_index is None or line_index != previous_index + 1:
                line_groups.append([])

            line_groups[-1].append(line)
            previous_index = line_index

        for lines in line_groups:
            elements.append({
                "type": "paragraph",
                "text": "\n".join(line["text"] for line in lines),
                "bbox": [
                    min(line["bbox"][0] for line in lines),
                    min(line["bbox"][1] for line in lines),
                    max(line["bbox"][2] for line in lines),
                    max(line["bbox"][3] for line in lines),
                ],
                "source_block_ids": [block_id],
            })

    # 4. 표 요소 생성
    for table in tables:
        elements.append({
            "type": "table",
            "text": None,
            "bbox": deepcopy(table["bbox"]),
            "source_table_id": table["table_id"],
            "status": table["status"],
            "row_count": table["row_count"],
            "col_count": table["col_count"],
            "header_candidate": deepcopy(table["header"]),
            "rows": deepcopy(table["rows"]),
        })

    # 5. 이미지 요소 생성
    for image in page_data.get("images", []):
        elements.append({
            "type": "image",
            "text": None,
            "bbox": deepcopy(image["bbox"]),
            "source_image_id": image["image_id"],
            "width": image["width"],
            "height": image["height"],
            "status": "unprocessed",
        })

    # 6. 임시 읽기 순서: 위쪽 → 왼쪽
    elements.sort(
        key=lambda element: (
            element["bbox"][1],
            element["bbox"][0],
        )
    )

    # 7. 연속된 텍스트 블록을 문단 단위로 병합
    elements = merge_paragraphs(
        elements,
        page_data.get("body_font_size"),
    )

    # 7. 페이지 내 고유 ID 및 순서 부여
    for index, element in enumerate(elements):
        element["element_id"] = f"p{page_number}_e{index}"
        element["page_number"] = page_number
        element["reading_order"] = index

    return {
        "page_number": page_number,
        "width": page_data["width"],
        "height": page_data["height"],
        "coordinate_system": page_data["coordinate_system"],
        "body_font_size": page_data.get("body_font_size"),
        "elements": elements,
        "source_blocks": deepcopy(blocks),
        "table_text_links": table_text_links,
        "table_error": page_data.get("table_error"),
    }


def normalize_document(layout_data: dict) -> dict:
    """PDF 전체를 정규화된 문서 구조로 변환"""

    pages = [
        normalize_page(page_data)
        for page_data in layout_data["pages"]
    ]

    return {
        "source_file": layout_data["source_file"],
        "page_count": layout_data["page_count"],
        "pages": pages,
    }



def merge_paragraphs(
    elements: list,
    body_font_size: float | None,
) -> list:
    """같은 문단에 속하는 연속 텍스트 블록 병합"""

    merged = []
    font_size = body_font_size or 12.0
    max_gap = font_size * 1.05
    max_indent = font_size * 1.7

    # 새 문단 또는 목록 항목이 시작되는 기호
    start_markers = ("○", "□", "※", "•", "▪", "v (", "- ")

    for element in elements:
        current = deepcopy(element)

        if current["type"] != "paragraph":
            merged.append(current)
            continue

        if not merged or merged[-1]["type"] != "paragraph":
            merged.append(current)
            continue

        previous = merged[-1]

        # 두 블록의 세로 간격과 왼쪽 시작 위치 비교
        gap = current["bbox"][1] - previous["bbox"][3]
        indent = abs(current["bbox"][0] - previous["bbox"][0])

        # 새 목록 항목인지 확인
        starts_new_item = current["text"].lstrip().startswith(
            start_markers
        )

        if (
            0 <= gap <= max_gap
            and indent <= max_indent
            and not starts_new_item
        ):
            previous_text = previous["text"]
            current_text = current["text"].strip()

            # 원본 줄 끝에 공백이 있으면 단어 사이 공백 유지
            separator = " " if previous_text.endswith(
                (" ", "\t", "\n")
            ) else ""

            previous["text"] = (
            previous_text.rstrip()
            + "\n"
            + current_text
            )

            # 병합된 원본 블록 추적
            previous["source_block_ids"].extend(
                current["source_block_ids"]
            )

            # 병합된 텍스트 전체의 좌표
            a = previous["bbox"]
            b = current["bbox"]

            previous["bbox"] = [
                min(a[0], b[0]),
                min(a[1], b[1]),
                max(a[2], b[2]),
                max(a[3], b[3]),
            ]

        else:
            merged.append(current)

    return merged
