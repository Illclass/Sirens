"""사이렌 통합 적재에 필요한 스키마와 벡터 차원을 확인합니다."""
import os

import psycopg
from dotenv import load_dotenv

from app.paths import ENV_FILE


MIGRATION_LOCK = 73459211024
REQUIRED_TABLES = (
    "content", "source_feed", "source_document", "document_attachment",
    "content_document", "content_attachment", "content_accident_type",
    "document_chunks", "sirens",
)


def require_schema_ready(connection):
    tables = connection.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = ANY(%s)
        """,
        (list(REQUIRED_TABLES),),
    ).fetchall()
    available = {row[0] for row in tables}

    if set(REQUIRED_TABLES) - available:
        raise ValueError(
            "통합 ERD 마이그레이션이 필요합니다. "
            "python -m scripts.sirens.migrate --apply 를 먼저 실행하세요."
        )

    columns = connection.execute(
        """
        SELECT attname, format_type(atttypid, atttypmod), attnotnull
        FROM pg_attribute
        WHERE attrelid = 'public.sirens'::regclass
          AND attname IN ('content_id', 'embedding', 'region', 'cause_object')
        """
    ).fetchall()
    definitions = {name: (kind, required) for name, kind, required in columns}

    if (
        definitions.get("content_id") != ("bigint", True)
        or definitions.get("embedding", (None,))[0] != "vector(1024)"
        or "region" not in definitions
        or "cause_object" not in definitions
    ):
        raise ValueError("사이렌 content_id 연결과 vector(1024) 스키마를 확인하세요.")

    chunk_type = connection.execute(
        """
        SELECT format_type(atttypid, atttypmod)
        FROM pg_attribute
        WHERE attrelid = 'public.document_chunks'::regclass AND attname = 'embedding'
        """
    ).fetchone()[0]

    if chunk_type != "vector(1024)":
        raise ValueError("문서 검색 조각 임베딩도 vector(1024)로 맞춰야 합니다.")


def check_database_schema():
    load_dotenv(ENV_FILE)

    if not os.getenv("DATABASE_URL"):
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

    with psycopg.connect(
        os.environ["DATABASE_URL"],
        connect_timeout=5,
        options="-c default_transaction_read_only=on",
    ) as connection:
        require_schema_ready(connection)
