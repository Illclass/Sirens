"""검증된 통계 한 기간을 전용 PostgreSQL 테이블에 적재한다."""

import os

import psycopg
from dotenv import load_dotenv

from app.paths import ENV_FILE


def get_connection():
    if "DATABASE_URL" not in os.environ:
        load_dotenv(ENV_FILE)

    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

    return psycopg.connect(database_url, connect_timeout=5, autocommit=True)


def load(connection, collection):
    period = collection.period
    period_key = (period.kind, period.start, period.end)
    lock_key = f"moel_fatal_accident_statistics:{period.kind}:{period.start}:{period.end}"
    records = [
        (*period_key, row.dimension, row.scope, row.category_code, row.category_name, row.is_total,
         row.accident_count, row.fatality_count, period.source_url, row.response_sha256, collection.collected_at)
        for row in collection.rows
    ]

    if not records:
        raise ValueError("적재할 통계가 없습니다.")

    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (lock_key,))
        cursor.execute(
            """
            SELECT max(collected_at) FROM public.moel_fatal_accident_statistics
            WHERE statistics_kind = %s AND period_start = %s AND period_end = %s
            """,
            period_key,
        )
        latest = cursor.fetchone()[0]

        if latest is not None and latest > collection.collected_at:
            raise ValueError("이미 더 최근에 수집한 같은 기간의 통계가 적재돼 있습니다.")

        cursor.execute(
            """
            DELETE FROM public.moel_fatal_accident_statistics
            WHERE statistics_kind = %s AND period_start = %s AND period_end = %s
            """,
            period_key,
        )
        cursor.executemany(
            """
            INSERT INTO public.moel_fatal_accident_statistics (
                statistics_kind, period_start, period_end, dimension, scope, category_code, category_name,
                is_total, accident_count, fatality_count, source_url, response_sha256, collected_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            records,
        )
    return len(records)
