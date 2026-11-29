"""수집이나 OCR을 실행하지 않고 사이렌과 근거 조문을 연결합니다."""

import argparse
import json

import psycopg

from app.db.sirens.law_links import process_pending_law_links


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backfill", action="store_true",
                        help="기존 사이렌의 누락된 연결을 대기열에 넣고 처리 가능한 건을 모두 처리합니다.")
    args = parser.parse_args(argv)

    try:
        summary = process_pending_law_links(backfill=args.backfill)
    except (psycopg.Error, ValueError) as error:
        summary = {"status": "failed", "error": type(error).__name__}

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return int(summary["status"] != "success")


if __name__ == "__main__":
    raise SystemExit(main())
