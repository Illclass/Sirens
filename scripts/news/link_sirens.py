"""대기 중인 사이렌의 뉴스를 검색하고 검증된 기사만 연결합니다."""
import argparse
import json
import sys
from uuid import UUID

import psycopg

from app.db.news.siren_search import process_pending_news


def main(argv=()):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retry-unverified", type=UUID, metavar="SIREN_ID",
                        help="검증된 기사가 없는 사이렌 한 건을 즉시 재시도합니다.")
    options = parser.parse_args(argv)
    try:
        if options.retry_unverified is None:
            result = process_pending_news()
        else:
            result = process_pending_news(siren_id=options.retry_unverified, retry_now=True)
    except (psycopg.Error, ValueError) as error:
        result = {"status": "partial", "errors": [{"error": type(error).__name__}]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["status"] != "success")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
