"""법령 게시판 수집 기록에서 첨부를 구조화."""
import json
from pathlib import Path

from app.collectors.moel.law_board import attachment_format, attachment_path
from scripts.moel.law_attachments import process_attachment


def run_structure(root: Path, post_id: str | None = None, *,
                  recover_table_geometry=False) -> dict:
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
                source = attachment_path(root, post["post_id"], attachment)

                if attachment_format(source, attachment["filename"]) not in {".pdf", ".hwpx"}:
                    result["skipped"] += 1
                    continue

                output, reused = process_attachment(
                    root, post, attachment, recover_table_geometry=recover_table_geometry,
                )
            except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
                fail(path, error, file_id)
                continue

            result["reused" if reused else "processed"] += 1
            result["outputs"].append(str(output))

    return result
