from copy import deepcopy
from statistics import median

from app.documents.pdf.normalize import find_containing_table


def analyze_page(page_data: dict) -> dict:
    # 원본 추출 결과를 변경하지 않도록 복사
    result = deepcopy(page_data)

    font_sizes = []

    for block in result["blocks"]:
        for line in block["lines"]:
            if find_containing_table(
                line["bbox"], result.get("tables", []),
            ) is not None:
                continue

            for span in line["spans"]:
                font_sizes.extend(
                    [span["size"]] * len(span["text"].strip())
                )

    # 글자 수를 반영해 페이지 내 대표 글자 크기 계산
    body_size = median(font_sizes) if font_sizes else None

    result["body_font_size"] = body_size

    # 제목과 작은 부제가 섞인 블록도 줄 단위로 분류
    line_blocks = []

    for block in result["blocks"]:
        for line_index, line in enumerate(block["lines"]):
            sizes = [
                span["size"]
                for span in line["spans"]
                for _ in span["text"].strip()
            ]

            is_heading = (
                sizes
                and body_size is not None
                and median(sizes) >= body_size * 1.3
                and len(line["text"]) <= 120
            )

            line_blocks.append({
                "block_id": block["block_id"],
                "line_index": line_index,
                "type": "heading_candidate" if is_heading else "text",
                "text": line["text"],
                "bbox": line["bbox"],
                "lines": [line],
            })

    result["headings"] = merge_headings(line_blocks)

    return result


def analyze_layout(pdf_data: dict) -> dict:
    pages = []

    for page_data in pdf_data["pages"]:
        pages.append(analyze_page(page_data))

    return {
        "source_file": pdf_data["source_file"],
        "page_count": pdf_data["page_count"],
        "pages": pages,
    }

def merge_headings(blocks: list) -> list:
    headings = []
    current = None

    for block in blocks:
        if block["type"] != "heading_candidate":
            current = None
            continue

        sizes = [
            span["size"]
            for line in block["lines"]
            for span in line["spans"]
        ]
        font_size = max(sizes)

        x0, y0, x1, y1 = block["bbox"]
        center_x = (x0 + x1) / 2

        if current is not None:
            gap = y0 - current["bbox"][3]

            if (
                0 <= gap <= font_size * 0.8
                and abs(center_x - current["center_x"]) <= 30
                and abs(font_size - current["font_size"]) <= 2
            ):
                current["text"] += " " + block["text"].strip()

                if block["block_id"] not in current["block_ids"]:
                    current["block_ids"].append(block["block_id"])

                current["line_refs"].append(
                    (block["block_id"], block["line_index"])
                )
                current["bbox"][0] = min(current["bbox"][0], x0)
                current["bbox"][1] = min(current["bbox"][1], y0)
                current["bbox"][2] = max(current["bbox"][2], x1)
                current["bbox"][3] = max(current["bbox"][3], y1)
                continue

        current = {
            "text": block["text"].strip(),
            "block_ids": [block["block_id"]],
            "line_refs": [(block["block_id"], block["line_index"])],
            "bbox": list(block["bbox"]),
            "center_x": center_x,
            "font_size": font_size,
        }
        headings.append(current)

    for heading in headings:
        del heading["center_x"]
        del heading["font_size"]

    return headings
