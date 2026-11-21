"""수집된 제·개정 법령의 PDF·HWPX 첨부 구조화"""
import argparse
import json
from pathlib import Path

from app.collectors.moel.law_board import attachment_format, attachment_path
from app.collectors.moel.revision import DEFAULT_ROOT
from scripts.moel.law_attachments import HWPX_VERSION, PDF_VERSION, process_attachment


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
                source = attachment_path(root, post["post_id"], attachment)

                if attachment_format(source, attachment["filename"]) not in {".pdf", ".hwpx"}:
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
