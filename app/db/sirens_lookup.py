"""유료 처리 전 사이렌 식별자와 DB 분류 목록을 조회합니다."""
import os
from contextlib import contextmanager

import psycopg
from dotenv import load_dotenv

from app.paths import ENV_FILE


@contextmanager
def open_siren_database():
    load_dotenv(ENV_FILE)
    if not os.getenv("DATABASE_URL"):
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")
    with psycopg.connect(
        os.environ["DATABASE_URL"], connect_timeout=5, autocommit=True,
        options="-c default_transaction_read_only=on",
    ) as connection:
        yield connection


def is_duplicate(connection, record_id, source_url, title):
    return connection.execute(
        """
        SELECT 1 FROM public.sirens
        WHERE id = %s OR source_image_url = %s OR title = %s
        LIMIT 1
        """,
        (record_id, source_url, title),
    ).fetchone() is not None


def load_accident_types(connection):
    return dict(
        (name, record_id)
        for record_id, name in connection.execute(
            "SELECT id, name FROM public.accident_types ORDER BY name"
        ).fetchall()
    )
