"""KOSHA image collection CLI. No OCR, embedding, DB write or scheduling."""
import argparse
import json

from app.collectors.kosha.collector import collect_sirens
from app.collectors.kosha.client import KoshaClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--max-downloads', type=int, default=None, help='새 이미지 다운로드 상한 (기본 제한 없음, 조회만: 0)')
    parser.add_argument('--max-pages', type=int, default=3, help='목록 페이지 조회 상한 (기본 3페이지)')
    parser.add_argument('--interval', type=float, default=1.0, help='요청 간 최소 간격, 0.5초 이상')
    args = parser.parse_args()
    result = collect_sirens(client=KoshaClient(interval=args.interval),
                            max_downloads=args.max_downloads, max_pages=args.max_pages)
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 1 if result.status == 'failed' else 0


if __name__ == '__main__':
    raise SystemExit(main())
