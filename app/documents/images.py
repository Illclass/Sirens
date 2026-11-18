
from copy import deepcopy
from pathlib import Path

import pymupdf


def save_file(path: Path, data: bytes) -> None:
    """기존 파일을 덮어쓰지 않고 저장"""

    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists():
        if path.read_bytes() != data:
            raise FileExistsError(
                f"내용이 다른 파일이 이미 존재합니다: {path}"
            )
        return

    temp_path = path.with_suffix(path.suffix + ".tmp")

    try:
        temp_path.write_bytes(data)
        temp_path.replace(path)

    finally:
        temp_path.unlink(missing_ok=True)


def extract_images(
    pdf_path: str | Path,
    normalized_document: dict,
    output_dir: str | Path,
) -> dict:
    """PDF 이미지 객체를 파일로 추출하고 JSON에 연결"""

    pdf_path = Path(pdf_path)
    output_dir = Path(output_dir)

    result = deepcopy(normalized_document)

    with pymupdf.open(pdf_path) as doc:
        if doc.is_encrypted:
            raise ValueError("암호화된 PDF입니다.")

        if len(doc) != len(result["pages"]):
            raise ValueError("PDF와 JSON의 페이지 수가 다릅니다.")

        for page_data in result["pages"]:
            page_number = page_data["page_number"]
            page = doc[page_number - 1]

            image_info = page.get_image_info(xrefs=True)

            elements = [
                e for e in page_data["elements"]
                if e["type"] == "image"
            ]

            for element in elements:
                index = element["source_image_id"] - 1

                if index >= len(image_info):
                    raise ValueError(
                        f"{page_number}페이지 이미지 번호 불일치"
                    )

                info = image_info[index]

                if not should_save_image(info):
                    element["extraction_status"] = "skipped_by_filter"
                    element["analysis_status"] = "not_required"
                    continue

                if any(
                    abs(a - b) > 1
                    for a, b in zip(
                        element["bbox"], info["bbox"]
                    )
                ):
                    raise ValueError(
                        f"{page_number}페이지 이미지 좌표 불일치"
                    )

                xref = info["xref"]
                file_stem = (
                    f"page_{page_number}_image_{index + 1}"
                )

                # PDF에 독립된 이미지 데이터가 있는 경우
                if xref:
                    image = doc.extract_image(xref)

                    if image is None:
                        raise ValueError(
                            f"이미지 추출 실패: xref={xref}"
                        )

                    extension = image["ext"]
                    image_bytes = image["image"]
                    method = "embedded"

                # 별도 xref가 없으면 표시 영역을 렌더링
                else:
                    rect = (
                        pymupdf.Rect(element["bbox"])
                        & page.rect
                    )

                    if rect.is_empty:
                        raise ValueError("이미지 영역이 비어 있습니다.")

                    pixmap = page.get_pixmap(
                        matrix=pymupdf.Matrix(2, 2),
                        clip=rect,
                        alpha=False,
                    )

                    extension = "png"
                    image_bytes = pixmap.tobytes("png")
                    method = "rendered_region"

                save_path = (
                    output_dir / f"{file_stem}.{extension}"
                )

                save_file(save_path, image_bytes)

                element["image_path"] = str(save_path)
                element["extraction_method"] = method
                element["analysis_status"] = "not_analyzed"

    return result


def render_visual_page(
    pdf_path: str | Path,
    page_number: int,
    output_dir: str | Path,
) -> Path:
    """PDF 한 페이지를 보이는 모습 그대로 PNG로 저장"""

    pdf_path = Path(pdf_path)
    output_dir = Path(output_dir)

    with pymupdf.open(pdf_path) as doc:
        if doc.is_encrypted:
            raise ValueError("암호화된 PDF입니다.")

        if not 1 <= page_number <= len(doc):
            raise ValueError("올바르지 않은 페이지 번호입니다.")

        page = doc[page_number - 1]

        # 큰 페이지에서도 메모리 과다 사용 방지
        scale = min(
            2.0,
            2400 / max(page.rect.width, page.rect.height)
        )

        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(scale, scale),
            alpha=False,
        )

        save_path = (
            output_dir / f"page_{page_number}_full.png"
        )

        save_file(save_path, pixmap.tobytes("png"))

        return save_path

def should_save_image(info: dict) -> bool:
    """작은 로고와 가늘게 분할된 이미지 제외"""

    width = info["width"]
    height = info["height"]

    if width <= 0 or height <= 0:
        return False

    # 짧은 변이 100px 미만이면 제외
    if min(width, height) < 100:
        return False

    # 지나치게 가늘고 긴 이미지 제외
    if max(width, height) / min(width, height) > 5:
        return False

    return True
