"""법령 게시판의 PDF·HWPX 첨부 구조화와 저장"""
import json
from pathlib import Path

from app.collectors.moel.law_board import (
    AttachmentIntegrityError, attachment_format, attachment_path, verify_attachment,
)
from app.collectors.moel.state import write_json
from app.documents.hwpx import EXTRACTION_VERSION as HWPX_VERSION
from app.documents.hwpx import extract_hwpx
from app.documents.pdf.extract import extract_pdf
from app.documents.pdf.layout import analyze_layout
from app.documents.pdf.normalize import normalize_document


PDF_VERSION = "pdf-v1"
PDF_TABLE_GEOMETRY_VERSION = "pdf-table-geometry-v1"


def process_attachment(root: Path, post: dict, attachment: dict, *,
                       recover_table_geometry=False) -> tuple[Path, bool]:
    """첨부 구조화 JSON의 경로와 재사용 여부 반환"""

    root = Path(root).resolve()
    post_id, file_id = post["post_id"], attachment["file_id"]

    source = attachment_path(root, post_id, attachment)
    suffix = attachment_format(source, attachment["filename"])
    if suffix not in {".pdf", ".hwpx"}:
        raise ValueError(f"지원하지 않는 첨부 형식: {suffix}")

    source_hash = verify_attachment(source, attachment["sha256"])

    post_url, attachment_url = post["source_url"], attachment["source_url"]
    if not all(isinstance(url, str) and url for url in (post_url, attachment_url)):
        raise ValueError("게시물 또는 첨부 원본 URL이 없습니다.")

    is_pdf = suffix == ".pdf"
    pdf_version = PDF_TABLE_GEOMETRY_VERSION if recover_table_geometry else PDF_VERSION
    units_key = "pages" if is_pdf else "sections"
    output = root / "structured" / post_id / f"{file_id}.json"

    if output.resolve() != output:
        raise ValueError("구조화 경로에 심볼릭 링크가 포함되어 있습니다.")

    metadata = {
        "external_id": post_id,
        "attachment_file_id": file_id,
        "source_url": post_url,
        "attachment_source_url": attachment_url,
        "original_filename": attachment["filename"],
        "title": post["title"],
        "registered_at": post["registered_at"],
        "source_file": str(source),
        "source_sha256": source_hash,
        "source_format": "pdf" if is_pdf else "hwpx",
        "mime_type": "application/pdf" if is_pdf else "application/hwp+zip",
        "extraction_version": pdf_version if is_pdf else HWPX_VERSION,
    }

    if output.is_file():
        try:
            saved = json.loads(output.read_text(encoding="utf-8"))
        except ValueError:
            saved = None

        if isinstance(saved, dict) and all(saved.get(key) == value for key, value in metadata.items()):
            units = saved.get(units_key)

            if isinstance(units, list) and units and all(
                isinstance(unit, dict) and isinstance(unit.get("elements"), list) for unit in units
            ):
                return output, True

    if is_pdf:
        extracted = extract_pdf(source, recover_table_geometry=True) if recover_table_geometry else extract_pdf(source)
        document = normalize_document(analyze_layout(extracted))

        verify_attachment(source, source_hash)
    else:
        document = extract_hwpx(source)

        if document["source_sha256"] != source_hash:
            raise AttachmentIntegrityError("구조화 중 HWPX 원본이 변경됐습니다.")

    if not document[units_key]:
        raise ValueError("문서 구조화 결과가 비어 있습니다.")

    write_json(output, {**document, **metadata})

    return output, False
