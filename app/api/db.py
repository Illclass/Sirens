"""API 요청마다 쓰는 읽기 전용 DB 연결입니다.

DATABASE_URL은 배치 크론잡과 같은 시크릿을 씁니다. 로컬에서는 프로젝트 .env를 읽습니다.
API는 조회만 하므로 연결을 읽기 전용으로 열어 실수로라도 쓰지 않게 합니다.
"""
import os

import dotenv
import psycopg

from app.paths import ENV_FILE


CONNECT_TIMEOUT = 5
STATEMENT_TIMEOUT = "10s"
CONNECTION_OPTIONS = f"-c default_transaction_read_only=on -c statement_timeout={STATEMENT_TIMEOUT}"

dotenv.load_dotenv(ENV_FILE)


def database_url():
    url = os.getenv("DATABASE_URL")

    if not url:
        # 설정 누락도 DB를 쓸 수 없는 상태이므로 API에서는 503으로 돌려줍니다.
        raise psycopg.OperationalError("DATABASE_URL이 설정되지 않았습니다.")

    return url


def get_connection():
    """FastAPI 의존성: 요청 동안 읽기 전용(autocommit) 연결을 열고 끝나면 닫습니다."""

    with psycopg.connect(
        database_url(),
        autocommit=True,
        connect_timeout=CONNECT_TIMEOUT,
        options=CONNECTION_OPTIONS,
    ) as connection:
        yield connection