"""고용노동부 훈령·예규·고시 수집부터 청킹까지 실행."""
import argparse
from pathlib import Path

from app.collectors.moel.client import CollectionError
from app.collectors.moel.instruction import DEFAULT_ROOT, collect
from app.collectors.moel.state import locked
from scripts.moel.instruction import chunk, structure
from scripts.moel.law_cli import print_result


def run_pipeline(*, root=DEFAULT_ROOT, post_id=None, skip_collection=False, baseline_size=100, max_pages=1000):
    if post_id is not None and not (isinstance(post_id, str) and post_id.isascii() and post_id.isdigit()):
        raise ValueError("게시물 ID가 올바르지 않습니다.")
    if baseline_size < 1 or max_pages < 1:
        raise ValueError("수집 한도가 올바르지 않습니다.")

    root = Path(root).resolve()
    with locked(root / "pipeline" / "state.json"):
        collection = None if skip_collection else collect(
            root=root, baseline_size=baseline_size, max_pages=max_pages,
        )
        structured = structure.run_structure(root, post_id)
        chunked = chunk.run_chunk(root, post_id, structured_paths=structured["outputs"])
        failed = sum(stage["failed"] for stage in (collection, structured, chunked) if stage is not None)
    return {"collection": collection, "structure": structured, "chunk": chunked, "failed": failed}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="구조화·청킹할 게시물 ID")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--skip-collection", action="store_true", help="저장된 수집 기록부터 처리")
    parser.add_argument("--baseline-size", type=int, default=100)
    parser.add_argument("--max-pages", type=int, default=1000)
    args = parser.parse_args(argv)

    try:
        result = run_pipeline(root=args.data_dir, post_id=args.post_id, skip_collection=args.skip_collection,
                              baseline_size=args.baseline_size, max_pages=args.max_pages)
    except (CollectionError, OSError, ValueError) as error:
        print_result({"error": str(error)})
        return 1
    print_result(result)
    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
