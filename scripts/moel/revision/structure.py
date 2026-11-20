"""수집된 제·개정 법령의 PDF·HWPX 첨부 구조화"""
import argparse
import json
from pathlib import Path

from app.collectors.moel.revision import DEFAULT_ROOT, file_hash
from app.collectors.moel.state import write_json
from app.documents.hwpx import EXTRACTION_VERSION as HWPX_VERSION
from app.documents.hwpx import extract_hwpx
from app.documents.pdf.extract import extract_pdf
from app.documents.pdf.layout import analyze_layout
from app.documents.pdf.normalize import normalize_document


PDF_VERSION = "pdf-v1"


def process_attachment(root: Path, post: dict, attachment: dict) -> tuple[Path, bool]:
    """첨부 구조화 JSON의 경로와 재사용 여부 반환"""

    root = Path(root).resolve()
    post_id, file_id = post["post_id"], attachment["file_id"]

    if not all(isinstance(key, str) and key.isascii() and key.isdigit() for key in (post_id, file_id)):
        raise ValueError("게시물 또는 첨부 ID가 올바르지 않습니다.")

    local_path = Path(attachment["local_path"])

    if (local_path.parts[:-1] != ("attachments", post_id)
            or not local_path.name.startswith(f"{file_id}_")):
        raise ValueError("수집 기록의 첨부 경로가 올바르지 않습니다.")

    path = root / local_path
    source = path.resolve()

    if source != path:
        raise ValueError("첨부 경로에 심볼릭 링크가 포함되어 있습니다.")

    suffix = Path(attachment["filename"]).suffix.lower()
    if suffix not in {".pdf", ".hwpx"}:
        raise ValueError(f"지원하지 않는 첨부 형식: {suffix}")

    source_hash = file_hash(source)

    if source_hash != attachment["sha256"]:
        raise ValueError("첨부 SHA-256이 수집 기록과 다릅니다.")

    post_url, attachment_url = post["source_url"], attachment["source_url"]
    if not all(isinstance(url, str) and url for url in (post_url, attachment_url)):
        raise ValueError("게시물 또는 첨부 원본 URL이 없습니다.")

    is_pdf = suffix == ".pdf"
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
        "extraction_version": PDF_VERSION if is_pdf else HWPX_VERSION,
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
        document = normalize_document(analyze_layout(extract_pdf(source)))

        if file_hash(source) != source_hash:
            raise ValueError("구조화 중 PDF 원본이 변경됐습니다.")
    else:
        document = extract_hwpx(source)

        if document["source_sha256"] != source_hash:
            raise ValueError("구조화 중 HWPX 원본이 변경됐습니다.")

    if not document[units_key]:
        raise ValueError("문서 구조화 결과가 비어 있습니다.")

    write_json(output, {**document, **metadata})

    return output, False


def run_structure(root: Path = DEFAULT_ROOT, post_id: str | None = None) -> dict:
    root = Path(root).resolve()
    records_dir = root / "structured"

    if post_id is not None and not (post_id.isascii() and post_id.isdigit()):
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    paths = [records_dir / f"{post_id}.json"] if post_id else sorted(records_dir.glob("*.json"))

    if not paths:
        raise ValueError("수집 기록이 없습니다.")

    result = {"processed": 0, "reused": 0, "skipped": 0, "failed": 0, "outputs": [], "errors": []}

    def fail(path, error, file_id=None):
        result["failed"] += 1
        result["errors"].append({"post_id": path.stem, "attachment_file_id": file_id, "error": str(error)})

    for path in paths:
        try:
            post = json.loads(path.read_text(encoding="utf-8"))

            if post["post_id"] != path.stem or not isinstance(post["attachments"], list):
                raise ValueError("수집 JSON의 게시물 ID 또는 첨부 목록이 올바르지 않습니다.")
        except (OSError, ValueError, KeyError, TypeError) as error:
            fail(path, error)
            continue

        for attachment in post["attachments"]:
            file_id = attachment.get("file_id") if isinstance(attachment, dict) else None

            try:
                if Path(attachment["filename"]).suffix.lower() not in {".pdf", ".hwpx"}:
                    result["skipped"] += 1
                    continue

                output, reused = process_attachment(root, post, attachment)
            except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
                fail(path, error, file_id)
                continue

            result["reused" if reused else "processed"] += 1
            result["outputs"].append(str(output))

    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="생략하면 수집된 전체 게시물 처리")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()

    try:
        result = run_structure(args.data_dir, args.post_id)
    except ValueError as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))

    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
