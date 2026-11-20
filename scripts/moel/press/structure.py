
import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path


from app.documents.pdf.extract import extract_pdf
from app.documents.pdf.layout import analyze_layout
from app.documents.pdf.normalize import normalize_document
from app.paths import PROJECT_ROOT as ROOT


DATA_DIR = ROOT / "data" / "moel" / "press"
ATTACHMENTS_DIR = DATA_DIR / "attachments"


def process_pdf(pdf_path: str | Path) -> Path:
    """원본 PDF를 분석하고 구조화 JSON을 저장"""

    pdf_path = Path(pdf_path).resolve()

    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF 파일 없음: {pdf_path}")

    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError("PDF 파일만 지원합니다.")

    # data/moel/press/attachments/<게시물ID>/<파일명>.pdf 구조 확인
    relative_path = pdf_path.relative_to(ATTACHMENTS_DIR)

    if len(relative_path.parts) != 2:
        raise ValueError("첨부파일 경로 구조가 올바르지 않습니다.")

    article_id = relative_path.parts[0]
    file_id = pdf_path.stem
    source_hash = hashlib.sha256(pdf_path.read_bytes()).hexdigest()

    json_path = (
        DATA_DIR / "structured" / article_id / f"{file_id}.json"
    )

    # 같은 원본의 정상 결과만 재사용하고 손상·변경된 결과는 다시 처리
    if json_path.exists():
        try:
            saved = json.loads(json_path.read_text(encoding="utf-8"))

            if (saved.get("source_sha256") == source_hash
                    and saved.get("source_file") == str(pdf_path)
                    and saved.get("pages")
                    and saved.get("external_id") == article_id
                    and saved.get("attachment_file_id") == file_id):
                return json_path
        except (ValueError, AttributeError):
            pass

    # 1. PDF 추출
    pdf_data = extract_pdf(pdf_path)

    # 2. 레이아웃 분석
    layout_data = analyze_layout(pdf_data)

    # 3. 정규화
    document = normalize_document(layout_data)

    # 4. 문서 식별 정보 추가
    document["external_id"] = article_id
    document["attachment_file_id"] = file_id
    document["source_sha256"] = source_hash

    # 5. JSON 저장
    json_path.parent.mkdir(parents=True, exist_ok=True)

    save_document(json_path, document)

    return json_path


def save_document(json_path: Path, document: dict):
    """기록 중 중단되어도 기존 JSON 유지"""

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=json_path.parent,
            prefix=json_path.name + ".", suffix=".tmp", delete=False,
        ) as file:
            temp_path = Path(file.name)

            json.dump(document, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())

        temp_path.replace(json_path)

    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def main():
    """터미널에서 PDF 경로를 받아 처리"""

    parser = argparse.ArgumentParser()
    parser.add_argument("pdf_path", help="구조화할 PDF 경로")
    args = parser.parse_args()

    output_path = process_pdf(args.pdf_path)
    print("구조화 JSON:", output_path)


if __name__ == "__main__":
    main()
