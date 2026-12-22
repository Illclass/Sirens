"""법령 게시판 명령의 공통 인자와 실행 결과 출력."""
import argparse
import json
import sys
from pathlib import Path

from app.collectors.moel.client import CollectionError


def print_result(result):
    print(json.dumps(result, ensure_ascii=False, indent=2))


def collect_main(collect, root, description, *, board=None):
    parser = argparse.ArgumentParser(description=description)

    if board is not None:
        parser.add_argument("--board", choices=[board], default=board)

    parser.add_argument("--data-dir", type=Path, default=root)
    parser.add_argument("--baseline-size", type=int, default=100, help="최초 실행에만 적용 (기본 100건)")
    parser.add_argument("--max-pages", type=int, default=1000, help="목록 조회 한도")
    args = parser.parse_args()

    try:
        result = collect(root=args.data_dir, baseline_size=args.baseline_size, max_pages=args.max_pages,
                         progress=lambda key, status: print(f"{key}: {status}", file=sys.stderr, flush=True))
    except (CollectionError, ValueError) as error:
        print_result({"error": str(error)})
        return 1
    print_result(result)
    return int(result["failed"] > 0)


def batch_main(run, root, description, *, redact_errors=False):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("post_id", nargs="?", help="생략하면 전체 게시물 처리")
    parser.add_argument("--data-dir", type=Path, default=root)
    args = parser.parse_args()

    handled_error = Exception if redact_errors else ValueError
    try:
        result = run(args.data_dir, args.post_id)
    except handled_error as error:
        print_result({"error": type(error).__name__ if redact_errors else str(error)})
        return 1
    print_result(result)
    return int(result["failed"] > 0)
