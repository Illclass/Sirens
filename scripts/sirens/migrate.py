"""기존 사이렌을 삭제하지 않고 통합 ERD에 연결합니다. 기본은 롤백 검증입니다."""
import argparse
import gzip
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from psycopg import sql

from app.paths import DATA_DIR, ENV_FILE, PROJECT_ROOT
from app.db.links import LinkWriter, read_records
from app.db.schema import MIGRATION_LOCK, require_schema_ready


MIGRATION_PATH = PROJECT_ROOT / "sql/migrations/001_sirens_content.sql"


def snapshot(connection):
    rows = connection.execute(
        "SELECT id::text, to_jsonb(s) FROM public.sirens s ORDER BY id"
    ).fetchall()
    return {record_id: values for record_id, values in rows}


def verify_preserved(connection, before):
    after = snapshot(connection)

    if set(before) != set(after):
        raise ValueError("기존 사이렌 UUID 집합이 변경됐습니다. 전체 작업을 롤백합니다.")

    for record_id, original in before.items():
        for key, value in original.items():
            # 새 연결 키만 채우고 기존 콘텐츠 연결은 변경하지 않습니다.
            if key == "content_id" and value is None:
                continue

            if after[record_id].get(key) != value:
                raise ValueError(
                    f"기존 데이터가 변경됐습니다: {record_id}, {key}. 롤백합니다."
                )

    return len(after)


def ensure_vector_dimensions(connection, table):
    definition = connection.execute(
        """
        SELECT format_type(atttypid, atttypmod)
        FROM pg_attribute
        WHERE attrelid = %s::regclass AND attname = 'embedding'
        """,
        (f"public.{table}",),
    ).fetchone()[0]

    if definition == "vector(1024)":
        return

    if not definition.startswith("vector"):
        raise ValueError(f"{table}의 기존 임베딩 형식을 확인하세요: {definition}")

    invalid = connection.execute(
        sql.SQL(
            "SELECT count(*) FROM {} WHERE embedding IS NOT NULL "
            "AND vector_dims(embedding) <> 1024"
        ).format(sql.Identifier("public", table))
    ).fetchone()[0]

    if invalid:
        raise ValueError(
            f"{table}에 1024차원이 아닌 기존 벡터가 있습니다. "
            "자르거나 삭제하지 않고 중단합니다."
        )

    connection.execute(
        sql.SQL(
            "ALTER TABLE {} ALTER COLUMN embedding TYPE vector(1024) "
            "USING embedding::vector(1024)"
        ).format(sql.Identifier("public", table))
    )


def verify_links(connection):
    missing = connection.execute(
        """
        SELECT count(*)
        FROM public.sirens s
        WHERE s.content_id IS NULL
           OR NOT EXISTS (
               SELECT 1 FROM public.content c
               WHERE c.content_id = s.content_id AND c.content_type = 'SIREN'
           )
           OR NOT EXISTS (
               SELECT 1
               FROM public.content_document cd
               JOIN public.content_attachment ca ON ca.content_id = cd.content_id
               JOIN public.document_attachment a
                 ON a.attachment_id = ca.attachment_id
                AND a.document_id = cd.document_id
               WHERE cd.content_id = s.content_id
           )
           OR (s.accident_type_id IS NOT NULL AND NOT EXISTS (
               SELECT 1 FROM public.content_accident_type ct
               WHERE ct.content_id = s.content_id
                 AND ct.accident_type_id = s.accident_type_id
           ))
        """
    ).fetchone()[0]

    if missing:
        raise ValueError(f"공통 콘텐츠·원문·첨부 연결이 누락된 사이렌이 {missing}건입니다.")

    missing_chunks = connection.execute(
        """
        SELECT count(*) FROM public.sirens s
        WHERE NOT EXISTS (
            SELECT 1 FROM public.document_chunks d
            WHERE d.content_id = s.content_id
              AND d.chunk_index = 0
              AND d.embedding IS NOT DISTINCT FROM s.embedding
        )
        """
    ).fetchone()[0]

    if missing_chunks:
        raise ValueError(f"기존 벡터가 보존된 검색 조각이 없는 사이렌이 {missing_chunks}건입니다.")


def table_counts(connection):
    counts = {}

    for table in (
        "sirens", "content", "source_document", "document_attachment",
        "content_document", "content_attachment", "content_accident_type",
        "document_chunks",
    ):
        counts[table] = connection.execute(
            sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier("public", table))
        ).fetchone()[0]

    return counts


def backfill(connection):
    writer = LinkWriter(connection)
    records = read_records(connection)
    linked = 0

    for index, record in enumerate(records, 1):
        if record["content_id"] is None:
            linked += 1

        writer.link_record(record)

        if index % 100 == 0:
            print(f"기존 데이터 연결: {index}/{len(records)}건", flush=True)

    return linked


def migrate(connection, *, verify_repeat=False):
    # 1. 실행 중인 적재 작업과 마이그레이션이 겹치지 않게 잠급니다.
    connection.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
    connection.execute("SET LOCAL search_path TO public, pg_catalog")
    connection.execute("LOCK TABLE public.sirens IN SHARE ROW EXCLUSIVE MODE")
    before = snapshot(connection)
    types_before = connection.execute(
        "SELECT id, name FROM public.accident_types ORDER BY id"
    ).fetchall()

    # 2. 테이블을 삭제하지 않고 사이렌 연결용 구조만 추가합니다.
    connection.execute(MIGRATION_PATH.read_text(encoding="utf-8"))
    ensure_vector_dimensions(connection, "sirens")
    ensure_vector_dimensions(connection, "document_chunks")
    register_vector(connection)

    # 3. 기존 UUID·본문·날짜·벡터는 수정하지 않고 연결만 보강합니다.
    linked = backfill(connection)
    connection.execute("ALTER TABLE public.sirens ALTER COLUMN content_id SET NOT NULL")
    count = verify_preserved(connection, before)
    types_after = connection.execute(
        "SELECT id, name FROM public.accident_types ORDER BY id"
    ).fetchall()

    if types_before != types_after:
        raise ValueError("기존 재해유형 ID 또는 이름이 변경됐습니다. 롤백합니다.")
    verify_links(connection)
    require_schema_ready(connection)
    counts = table_counts(connection)

    # 4. 검증 모드에서는 같은 작업을 반복해도 부모·연결 행이 늘지 않는지 봅니다.
    if verify_repeat:
        if backfill(connection) != 0 or table_counts(connection) != counts:
            raise ValueError("반복 실행 시 중복 데이터가 생겼습니다. 롤백합니다.")

        verify_preserved(connection, before)
        verify_links(connection)

    vector_hash = hashlib.sha256(
        json.dumps(
            {key: value.get("embedding") for key, value in before.items()},
            sort_keys=True,
        ).encode()
    ).hexdigest()

    return {
        "existing_rows_preserved": count,
        "accident_type_rows_preserved": len(types_after),
        "new_content_links": linked,
        "counts": counts,
        "embedding_dimensions": 1024,
        "original_embedding_hash": vector_hash,
        "repeat_verified": verify_repeat,
    }


def write_backup(connection, directory):
    records = snapshot(connection)
    types = [row[0] for row in connection.execute(
        "SELECT to_jsonb(t) FROM public.accident_types t ORDER BY id"
    ).fetchall()]
    path = directory / "before_migration.json.gz"

    with gzip.open(path, "wt", encoding="utf-8") as backup:
        json.dump({"sirens": records, "accident_types": types}, backup, ensure_ascii=False)

    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="검증 후 변경을 커밋합니다.")
    parser.add_argument("--verify-repeat", action="store_true", help="중복 실행 검증도 수행합니다.")
    args = parser.parse_args(argv)
    load_dotenv(ENV_FILE)

    stamp = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d_%H%M%S_%f")
    directory = DATA_DIR / "sirens/migrations" / stamp
    directory.mkdir(parents=True, exist_ok=False)

    try:
        with psycopg.connect(
            os.environ["DATABASE_URL"], connect_timeout=5, autocommit=True,
        ) as connection:
            with connection.transaction():
                connection.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
                connection.execute("LOCK TABLE public.sirens IN SHARE ROW EXCLUSIVE MODE")
                backup = write_backup(connection, directory)
                result = migrate(connection, verify_repeat=args.verify_repeat)
                result.update(applied=args.apply, backup=str(backup))

                if not args.apply:
                    raise psycopg.Rollback()

        (directory / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        print("마이그레이션 적용 완료" if args.apply else "검증 완료: DB 변경은 롤백했습니다.")
        return 0

    except Exception as error:
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(f"마이그레이션 실패: {message}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
