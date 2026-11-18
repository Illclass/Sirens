
import argparse
import json
from pathlib import Path

from app.documents.pdf import extract_pdf
from app.documents.layout import analyze_layout
from app.documents.normalize import normalize_document
from app.documents.images import extract_images, render_visual_page


ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "moel"
ATTACHMENTS_DIR = DATA_DIR / "attachments"


def process_pdf(pdf_path: str | Path) -> Path:
    """PDF를 분석하고 이미지와 구조화 JSON을 저장"""

    pdf_path = Path(pdf_path).resolve()

    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF 파일 없음: {pdf_path}")

    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError("PDF 파일만 지원합니다.")

    # data/moel/attachments/<게시물ID>/<파일명>.pdf 구조 확인
    relative_path = pdf_path.relative_to(ATTACHMENTS_DIR)
    if len(relative_path.parts) != 2:
        raise ValueError("첨부파일 경로 구조가 올바르지 않습니다.")

    article_id = relative_path.parts[0]
    file_id = pdf_path.stem

    image_dir = DATA_DIR / "images" / article_id / file_id
    json_path = (
        DATA_DIR / "structured" / article_id / f"{file_id}.json"
    )

    # 기존 구조화 결과를 유지하고 페이지 이미지 경로만 보충
    if json_path.exists():
        with json_path.open(encoding="utf-8") as file:
            document = json.load(file)

        save_page_images(pdf_path, document, image_dir)
        save_document(json_path, document)
        return json_path

    # 1. PDF 추출
    pdf_data = extract_pdf(pdf_path)

    # 2. 레이아웃 분석
    layout_data = analyze_layout(pdf_data)

    # 3. 정규화
    document = normalize_document(layout_data)

    # 4. 이미지 원본 추출
    document = extract_images(
        pdf_path,
        document,
        image_dir,
    )

    save_page_images(pdf_path, document, image_dir)

    # 5. 문서 식별 정보 추가
    document["external_id"] = article_id
    document["attachment_file_id"] = file_id

    # 6. JSON 저장
    json_path.parent.mkdir(parents=True, exist_ok=True)

    save_document(json_path, document)

    return json_path


def save_page_images(pdf_path: Path, document: dict, image_dir: Path):
    """분할 이미지와 도형을 포함한 페이지 전체 저장"""

    for page in document["pages"]:
        image_path = render_visual_page(
            pdf_path, page["page_number"], image_dir,
        )
        page["page_image_path"] = str(image_path)


def save_document(json_path: Path, document: dict):
    """기록 중 중단되어도 기존 JSON 유지"""

    temp_path = json_path.with_suffix(".json.tmp")

    with temp_path.open("w", encoding="utf-8") as file:
        json.dump(
            document,
            file,
            ensure_ascii=False,
            indent=2,
        )

    temp_path.replace(json_path)


def main():
    """터미널에서 PDF 경로를 받아 처리"""

    parser = argparse.ArgumentParser()
    parser.add_argument("pdf_path", help="구조화할 PDF 경로")
    args = parser.parse_args()

    output_path = process_pdf(args.pdf_path)
    print("구조화 JSON:", output_path)


if __name__ == "__main__":
    main()
