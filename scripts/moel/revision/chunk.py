"""제·개정 법령 구조화 JSON을 청크로 저장"""
import argparse
import json
from pathlib import Path

from app.collectors.moel.revision import DEFAULT_ROOT
from app.collectors.moel.state import write_json
from app.documents.chunkers.revision import chunk_document


def process_document(root: Path, path: Path) -> tuple[Path, bool]:
    """청크 JSON의 경로와 재사용 여부 반환"""

    post_id, file_id = path.parent.name, path.stem

    if (not all(key.isascii() and key.isdigit() for key in (post_id, file_id))
            or path.resolve() != path):
        raise ValueError("구조화 JSON의 경로가 올바르지 않습니다.")

    document = json.loads(path.read_text(encoding="utf-8"))

    if document["external_id"] != post_id or document["attachment_file_id"] != file_id:
        raise ValueError("구조화 JSON의 게시물 또는 첨부 ID가 경로와 다릅니다.")

    metadata = {key: document.get(key) for key in ("title", "registered_at")}
    result = chunk_document(document, metadata)

    if not result["chunks"]:
        raise ValueError("청킹할 본문이나 표가 없습니다.")

    result["attachment_source_url"] = document.get("attachment_source_url")
    output = root / "chunks" / post_id / f"{file_id}.json"

    if output.resolve() != output:
        raise ValueError("청크 저장 경로에 심볼릭 링크가 포함되어 있습니다.")

    if output.is_file():
        try:
            if json.loads(output.read_text(encoding="utf-8")) == result:
                return output, True
        except ValueError:
            pass

    write_json(output, result)

    return output, False


def run_chunk(root: Path = DEFAULT_ROOT, post_id: str | None = None) -> dict:
    root = Path(root).resolve()
    structured = root / "structured"

    if post_id is not None and not (post_id.isascii() and post_id.isdigit()):
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    pattern = f"{post_id}/*.json" if post_id else "*/*.json"
    paths = sorted(structured.glob(pattern))

    if not paths:
        raise ValueError("첨부 구조화 JSON이 없습니다.")

    result = {"processed": 0, "reused": 0, "failed": 0, "outputs": [], "errors": []}

    for path in paths:
        try:
            output, reused = process_document(root, path)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            result["failed"] += 1
            result["errors"].append({
                "post_id": path.parent.name,
                "attachment_file_id": path.stem,
                "error": str(error),
            })
            continue

        result["reused" if reused else "processed"] += 1
        result["outputs"].append(str(output))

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
