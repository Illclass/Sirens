"""법령 게시판의 PDF·HWPX 첨부 구조화와 저장"""
import json
from pathlib import Path

from app.collectors.moel.law_board import (
    AttachmentIntegrityError, attachment_format, attachment_path, verify_attachment,
)
from app.collectors.moel.state import write_json
from app.collectors.moel.storage import MIME_TYPES
from app.documents.hwpx import EXTRACTION_VERSION as HWPX_VERSION
from app.documents.hwpx import extract_hwpx


def process_attachment(root: Path, post: dict, attachment: dict, *,
                       structure_pdf, pdf_version, legacy_versions=None, structure_legacy=None) -> tuple[Path, bool]:
    """첨부 구조화 JSON의 경로와 재사용 여부 반환"""

    root = Path(root).resolve()
    post_id, file_id = post["post_id"], attachment["file_id"]

    source = attachment_path(root, post_id, attachment)
    suffix = attachment_format(source, attachment["filename"])
    legacy_version = (legacy_versions or {}).get(suffix)

    if suffix not in {".pdf", ".hwpx"} and not legacy_version:
        raise ValueError(f"지원하지 않는 첨부 형식: {suffix}")

    source_hash = verify_attachment(source, attachment["sha256"])

    post_url, attachment_url = post["source_url"], attachment["source_url"]

    if not all(isinstance(url, str) and url for url in (post_url, attachment_url)):
        raise ValueError("게시물 또는 첨부 원본 URL이 없습니다.")

    is_pdf = suffix == ".pdf"
    units_key = "text_groups" if legacy_version else "pages" if is_pdf else "sections"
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
        "source_format": suffix[1:],
        "mime_type": MIME_TYPES[suffix],
        "extraction_version": legacy_version or (pdf_version if is_pdf else HWPX_VERSION),
    }

    if output.is_file():
        try:
            saved = json.loads(output.read_text(encoding="utf-8"))
        except ValueError:
            saved = None

        if isinstance(saved, dict) and all(saved.get(key) == value for key, value in metadata.items()):
            units = saved.get(units_key)

            if isinstance(units, list) and units and all(
                isinstance(unit, list) and len(unit) == 2 and isinstance(unit[1], list) if legacy_version
                else isinstance(unit, dict) and isinstance(unit.get("elements"), list) for unit in units
            ):
                return output, True

    if legacy_version:
        document = structure_legacy(source, suffix)
        verify_attachment(source, source_hash)
    elif is_pdf:
        document = structure_pdf(source)

        verify_attachment(source, source_hash)
    else:
        document = extract_hwpx(source)

        if document["source_sha256"] != source_hash:
            raise AttachmentIntegrityError("구조화 중 HWPX 원본이 변경됐습니다.")

    if not document[units_key]:
        raise ValueError("문서 구조화 결과가 비어 있습니다.")

    write_json(output, {**document, **metadata})

    return output, False
