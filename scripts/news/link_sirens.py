"""대기 중인 사이렌의 뉴스 검색과 기사 후보 연결을 실행합니다."""
import json

import psycopg

from app.db.news.siren_search import process_pending_news


def main():
    try:
        result = process_pending_news()
    except (psycopg.Error, ValueError) as error:
        result = {"status": "partial", "errors": [{"error": type(error).__name__}]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["status"] != "success")


if __name__ == "__main__":
    raise SystemExit(main())
