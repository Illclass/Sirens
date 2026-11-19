"""사이렌 통합 적재에 필요한 스키마와 벡터 차원을 확인합니다."""
import os

import psycopg
from dotenv import load_dotenv

from app.paths import ENV_FILE
from app.rag.sirens.embeddings import DIMENSIONS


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
            "사이렌 적재에 필요한 테이블이 없습니다. "
            "DB 구조를 변경하지 말고 대상 DB와 스키마를 확인하세요."
        )

    columns = connection.execute(
        """
        SELECT attname, format_type(atttypid, atttypmod), attnotnull
        FROM pg_attribute
        WHERE attrelid = 'public.sirens'::regclass
          AND attname IN ('content_id', 'embedding', 'region', 'cause_object', 'image_key')
        """
    ).fetchall()
    definitions = {name: (kind, required) for name, kind, required in columns}

    if (
        definitions.get("content_id") != ("bigint", True)
        or definitions.get("embedding", (None,))[0] != f"vector({DIMENSIONS})"
        or "region" not in definitions
        or "cause_object" not in definitions
    ):
        raise ValueError(f"사이렌 content_id 연결과 vector({DIMENSIONS}) 스키마를 확인하세요. DB 구조를 변경하지 말고 대상 DB 설정을 확인하세요.")

    if "image_key" not in definitions:
        raise ValueError("sirens.image_key 컬럼이 없습니다. 최신 DB 스키마와 연결 대상을 확인하세요.")

    chunk_type = connection.execute(
        """
        SELECT format_type(atttypid, atttypmod)
        FROM pg_attribute
        WHERE attrelid = 'public.document_chunks'::regclass AND attname = 'embedding'
        """
    ).fetchone()[0]

    if chunk_type != f"vector({DIMENSIONS})":
        raise ValueError(f"문서 검색 조각 embedding은 vector({DIMENSIONS})여야 합니다. DB 구조를 변경하지 말고 대상 DB 설정을 확인하세요.")

    storage_column = connection.execute(
        """
        SELECT attname FROM pg_attribute
        WHERE attrelid = 'public.document_attachment'::regclass
          AND attname = 'storage_key' AND NOT attisdropped
        """
    ).fetchone()
    if storage_column is None:
        raise ValueError("document_attachment.storage_key 컬럼이 없습니다. 최신 DB 스키마와 연결 대상을 확인하세요.")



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
