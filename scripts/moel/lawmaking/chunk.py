"""입법·행정예고 구조화 JSON을 청크로 저장"""
import argparse
import json
import re
from pathlib import Path

from app.collectors.moel.lawmaking import DEFAULT_ROOT
from app.collectors.moel.state import write_json
from app.documents.chunkers.lawmaking import chunk_document


def process_attachment(root, notice, attachment):
    post_id, file_id = notice["post_id"], attachment["attachment_file_id"]
    relative = Path("structured", post_id, f"{file_id}.json")
    path = root / relative

    if (not re.fullmatch(r"[0-9]+", file_id) or Path(attachment["structured_path"]) != relative
            or path.resolve() != path):
        raise ValueError("첨부 구조화 JSON의 경로가 올바르지 않습니다.")

    document = json.loads(path.read_bytes())
    result = chunk_document(document, notice, attachment)
    if not result["chunks"]:
        raise ValueError("청킹할 본문이나 표가 없습니다.")

    output = root / "chunks" / post_id / f"{file_id}.json"
    if output.resolve() != output:
        raise ValueError("청크 저장 경로에 심볼릭 링크가 포함되어 있습니다.")

    try:
        saved = json.loads(output.read_bytes()) if output.is_file() else None
    except ValueError:
        saved = None

    if saved == result:
        return output, True

    write_json(output, result)

    return output, False


def run_chunk(root=DEFAULT_ROOT, post_id=None):
    root = Path(root).resolve()
    directory = root / "notices"

    if post_id is not None and not re.fullmatch(r"[0-9]+", post_id):
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    paths = [directory / f"{post_id}.json"] if post_id else sorted(directory.glob("*.json"))
    if not paths:
        raise ValueError("예고 구조화 기록이 없습니다.")

    result = {"processed": 0, "reused": 0, "skipped": 0, "failed": 0, "outputs": [], "errors": []}

    for path in paths:
        try:
            if not re.fullmatch(r"[0-9]+", path.stem) or path.resolve() != path:
                raise ValueError("예고 구조화 기록의 경로가 올바르지 않습니다.")

            notice = json.loads(path.read_bytes())
            if notice["post_id"] != path.stem or not isinstance(notice["attachments"], list):
                raise ValueError("예고 구조화 기록이 올바르지 않습니다.")
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            result["failed"] += 1
            result["errors"].append({"post_id": path.stem, "error": str(error)})
            continue

        for attachment in notice["attachments"]:
            try:
                if attachment["structured_path"] is None:
                    result["skipped"] += 1
                    continue

                output, reused = process_attachment(root, notice, attachment)
                result["reused" if reused else "processed"] += 1
                result["outputs"].append(str(output))
            except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
                result["failed"] += 1
                file_id = attachment.get("attachment_file_id") if isinstance(attachment, dict) else None
                result["errors"].append({"post_id": path.stem, "attachment_file_id": file_id, "error": str(error)})

    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="생략하면 구조화된 전체 게시물 처리")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()

    try:
        result = run_chunk(args.data_dir, args.post_id)
    except ValueError as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))

    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
