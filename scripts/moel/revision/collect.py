"""Collect the latest revision notices, then follow new posts on later runs."""
import argparse
import json
import sys
from pathlib import Path

from app.collectors.moel.client import CollectionError
from app.collectors.moel.revision import DEFAULT_ROOT, collect


def main():
    parser = argparse.ArgumentParser(description='MOEL 최근 제·개정 법령: 최초 100건 → 신규 수집')
    parser.add_argument('--board', choices=['revision'], default='revision')
    parser.add_argument('--data-dir', type=Path, default=DEFAULT_ROOT)
    parser.add_argument('--baseline-size', type=int, default=100, help='최초 실행에만 적용 (기본 100건)')
    parser.add_argument('--max-pages', type=int, default=1000, help='목록 조회 한도; 미완료 시 오류')

    args = parser.parse_args()

    try:
        result = collect(root=args.data_dir, baseline_size=args.baseline_size, max_pages=args.max_pages,
                         progress=lambda key, status: print(f'{key}: {status}', file=sys.stderr, flush=True))
    except (CollectionError, ValueError) as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))

    return int(result['failed'] > 0)


if __name__ == '__main__':
    sys.exit(main())
