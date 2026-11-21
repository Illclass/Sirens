from pathlib import Path
from app.documents.pdf.tables import extract_tables
import pymupdf


def extract_page(page, *, recover_table_geometry=False) -> dict:
    # 이미지 바이너리 제외, 텍스트 구조 추출
    flags = (
        pymupdf.TEXTFLAGS_DICT
        & ~pymupdf.TEXT_PRESERVE_IMAGES
    )

    data = page.get_text("dict", flags=flags)

    blocks = []

    for block in data["blocks"]:
        if block["type"] != 0:
            continue

        lines = []

        for line in block["lines"]:
            spans = []

            for span in line["spans"]:
                if not span["text"].strip():
                    continue

                spans.append({
                    "text": span["text"],
                    "font": span["font"],
                    "size": span["size"],
                    "flags": span["flags"],
                    "bbox": list(span["bbox"]),
                })

            if spans:
                lines.append({
                    "text": "".join(s["text"] for s in spans),
                    "bbox": list(line["bbox"]),
                    "spans": spans,
                })

        if not lines:
            continue

        blocks.append({
            "block_id": block["number"],
            "type": "text",
            "text": "\n".join(line["text"] for line in lines),
            "bbox": list(block["bbox"]),
            "lines": lines,
        })

    images = []

    for index, image in enumerate(
        page.get_image_info(), start=1
    ):
        images.append({
            "image_id": index,
            "type": "image",
            "bbox": list(image["bbox"]),
            "width": image["width"],
            "height": image["height"],
        })

    table_error = None

    try:
        tables = extract_tables(page, recover_geometry=recover_table_geometry)
    except Exception as error:
        table_error = str(error)
        tables = []

    return {
        "page_number": page.number + 1,
        "width": page.rect.width,
        "height": page.rect.height,
        "coordinate_system": "pymupdf",
        "blocks": blocks,
        "images": images,
        "tables": tables,
        "table_error": table_error,
    }


def extract_pdf(pdf_path: str | Path, *, recover_table_geometry=False) -> dict:
    pdf_path = Path(pdf_path)

    if not pdf_path.is_file():
        raise FileNotFoundError(
            f"PDF 파일 없음: {pdf_path}"
        )

    pages = []

    with pymupdf.open(pdf_path) as doc:
        if doc.is_encrypted:
            raise ValueError(
                f"암호화된 PDF: {pdf_path}"
            )

        for page in doc:
            pages.append(extract_page(page, recover_table_geometry=recover_table_geometry))

    return {
        "source_file": str(pdf_path),
        "page_count": len(pages),
        "pages": pages,
    }
