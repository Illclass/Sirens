"""재해조사보고서 수집·구조화·청킹을 로컬에서 실행."""
import argparse
import json
from pathlib import Path

from pymupdf import FileDataError

from app.collectors.moel.client import CollectionError
from app.collectors.moel.investigation import DEFAULT_ROOT, collect, local_path, read_post
from app.collectors.moel.state import locked
from scripts.moel.investigation import chunk, structure


def _report_failure(result, stage, post_id, error, *, file_id=None):
    message = str(error) if isinstance(error, (CollectionError, ValueError)) else type(error).__name__
    result["failed"] += 1
    result["errors"].append({
        "stage": stage,
        "post_id": post_id,
        "file_id": file_id,
        "error": message,
    })


def process(root, stage, post_ids=(), *, failed_pages=()):
    result = {
        "processed": 0,
        "needs_review": 0,
        "failed": 0,
        "chunk_count": 0,
        "documents": [],
        "errors": [],
    }

    with locked(local_path(root, "collection", "investigation.json")):
        directory = local_path(root, "raw")
        selected = list(dict.fromkeys(post_ids))

        if not selected and stage != "run":
            selected = sorted(path.stem for path in directory.glob("*.json"))

        # 목록 조회가 실패해도 해당 페이지에서 보관한 원본은 재사용한다.
        if failed_pages:
            for path in sorted(directory.glob("*.json")):
                if path.stem in selected:
                    continue
                try:
                    post = read_post(root, path.stem)
                except (CollectionError, OSError, ValueError):
                    continue
                if post.get("list_url") in failed_pages:
                    selected.append(path.stem)

        if not selected:
            raise ValueError("수집 기록이 없습니다.")

        for post_id in selected:
            try:
                post = read_post(root, post_id)
            except (CollectionError, OSError, ValueError) as error:
                _report_failure(result, "manifest", post_id, error)
                continue

            metadata = {key: value for key, value in post.items() if key != "attachments"}

            for attachment in post["attachments"]:
                file_id = attachment["file_id"]
                current_stage = "structure" if stage in {"run", "structure"} else "chunk"

                try:
                    if current_stage == "structure":
                        structured = structure.process_attachment(root, metadata, attachment)
                    else:
                        structured = chunk.read_structured(root, metadata, attachment)

                    chunk_count = 0
                    if stage in {"run", "chunk"}:
                        current_stage = "chunk"
                        output = chunk.process_document(root, structured)
                        chunk_count = len(output["chunks"])
                except (CollectionError, FileDataError, OSError, ValueError, KeyError, TypeError) as error:
                    _report_failure(result, current_stage, post_id, error, file_id=file_id)
                    continue

                warnings = structured["warnings"]
                result["processed"] += 1
                result["needs_review"] += bool(warnings)
                result["chunk_count"] += chunk_count
                result["documents"].append({
                    "post_id": post_id,
                    "file_id": file_id,
                    "chunk_count": chunk_count,
                    "warnings": warnings,
                })

    return result


def main(stage=None):
    parser = argparse.ArgumentParser(description=__doc__)
    if stage is None:
        parser.add_argument("stage", choices=("collect", "structure", "chunk", "run"))

    parser.add_argument("--data-dir", "--root", dest="root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--page", action="append", type=int, help="수집할 목록 페이지")
    parser.add_argument("--post-id", action="append", help="처리할 게시물 ID. 여러 번 지정 가능")
    parser.add_argument("--baseline-size", type=int, default=100, help="증분 모드의 최초 수집 건수")
    parser.add_argument("--max-pages", type=int, default=1000, help="자동 목록 조회 한도")
    args = parser.parse_args()
    stage = stage or args.stage

    if args.post_id and any(not key.isascii() or not key.isdigit() for key in args.post_id):
        parser.error("--post-id는 숫자만 지정하세요.")
    if args.page and stage in {"structure", "chunk"}:
        parser.error("--page는 collect 또는 run 단계에서 사용하세요.")

    root = args.root.resolve()
    result = {"collection": None, "processing": None, "failed": 0}

    try:
        post_ids = args.post_id or []
        failed_pages = ()

        if stage in {"collect", "run"}:
            pages = args.page
            if stage == "run" and not pages and not post_ids:
                pages = [1]
            collection = collect(
                root,
                pages=pages,
                post_ids=post_ids,
                baseline_size=args.baseline_size,
                max_pages=args.max_pages,
            )
            result["collection"] = collection
            result["failed"] += collection["failed"]
            post_ids = collection["post_ids"]
            if not args.post_id:
                failed_pages = collection["failed_pages"]

        if stage != "collect":
            processing = process(root, stage, post_ids, failed_pages=failed_pages)
            result["processing"] = processing
            result["failed"] += processing["failed"]
    except (CollectionError, OSError, ValueError) as error:
        result["error"] = str(error)
        result["failed"] += 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
