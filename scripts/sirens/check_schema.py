"""이미지 저장 관련 실제 DB 컬럼명만 읽기 전용으로 출력합니다. AWS에는 접속하지 않습니다."""
import json
import os

import psycopg
from dotenv import load_dotenv

from app.db.sirens.image_schema import image_schema_report
from app.paths import ENV_FILE


def main():
    try:
        load_dotenv(ENV_FILE)
        database_url = os.getenv("DATABASE_URL")
        if not database_url:
            print("DATABASE_URL이 설정되지 않았습니다.")
            return 1
        with psycopg.connect(database_url, connect_timeout=5,
                             options="-c default_transaction_read_only=on") as connection:
            report = image_schema_report(connection)
    except Exception as error:
        print(f"DB 컬럼 확인 실패: {type(error).__name__}. 연결과 권한을 확인하세요.")
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
