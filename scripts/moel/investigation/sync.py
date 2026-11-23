"""신규 재해조사보고서를 찾아 원본 PDF와 게시물 정보를 로컬에 수집."""
import argparse
import json
from pathlib import Path

from app.collectors.moel.client import CollectionError
from app.collectors.moel.investigation import DEFAULT_ROOT, sync_reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--baseline-size", type=int, default=100, help="최초 수집에만 적용")
    parser.add_argument("--max-pages", type=int, default=1000)
    args = parser.parse_args()

    try:
        result = sync_reports(args.data_dir, baseline_size=args.baseline_size, max_pages=args.max_pages)
    except (CollectionError, OSError, ValueError) as error:
        print(json.dumps({"failed": 1, "error": str(error)}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
