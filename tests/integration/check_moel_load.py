"""실제 JSON과 PostgreSQL로 load.py를 검증하고 모든 DB 변경을 롤백합니다."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import tempfile
from unittest.mock import patch
from uuid import uuid4

from dotenv import load_dotenv
import psycopg
from psycopg import sql
from pgvector.psycopg import register_vector

from app.db.moel import press as moel
from app.paths import PROJECT_ROOT, ENV_FILE
from scripts.moel.press import load
from tests.integration.check_moel_db import snapshot


def main():
    load_dotenv(ENV_FILE)
    schema = "test_moel_load_" + uuid4().hex
    report = {}
    with tempfile.TemporaryDirectory() as directory, \
         psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as connection:
        root = Path(directory).resolve()
        data = root / "data/moel/press"
        original = PROJECT_ROOT / "data/moel/press"
        # 실제 결과를 복사하고 임시 PDF 경로만 연결합니다. 원본 파일은 변경하지 않습니다.
        for folder in ("raw", "structured", "chunks", "embeddings"):
            source = original / folder / ("20266.json" if folder == "raw" else "20266/20261101187.json")
            target = data / source.relative_to(original)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        shutil.copytree(original / "attachments/20266", data / "attachments/20266")
        for folder in ("structured", "chunks"):
            path = data / folder / "20266/20261101187.json"
            value = json.loads(path.read_text())
            value["source_file"] = str(data / "attachments/20266/20261101187.pdf")
            for chunk in value.get("chunks", []):
                chunk["source_file"] = value["source_file"]
            path.write_text(json.dumps(value, ensure_ascii=False))
        paths = [original / "raw/20266.json", original / "structured/20266/20261101187.json",
                 original / "chunks/20266/20261101187.json", original / "embeddings/20266/20261101187.json"]
        originals = {p: p.read_bytes() for p in paths}
        register_vector(connection)
        schemas = [r[0] for r in connection.execute(
            "SELECT nspname FROM pg_namespace WHERE nspname='public' OR nspname LIKE 'legacy_v1_%'"
        )]
        before = snapshot(connection, schemas)
        sequences = connection.execute(
            "SELECT schemaname, sequencename, last_value FROM pg_sequences "
            "WHERE schemaname = ANY(%s) ORDER BY 1, 2", (schemas,),
        ).fetchall()
        connection.rollback()
        try:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            connection.execute(sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(schema)))
            tables = ("source_feed", "content", "source_document", "content_document",
                      "document_attachment", "content_attachment", "document_chunks")
            for table in tables:
                connection.execute(sql.SQL("CREATE TABLE {} (LIKE public.{} INCLUDING ALL)").format(
                    sql.Identifier(table), sql.Identifier(table),
                ))
            for table in tables:
                for name, definition in connection.execute(
                    "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conrelid=%s::regclass AND contype='f'", ("public." + table,),
                ).fetchall():
                    connection.execute(sql.SQL("ALTER TABLE {} ADD CONSTRAINT {} {}").format(
                        sql.Identifier(table), sql.Identifier(name),
                        sql.SQL(definition.replace("REFERENCES public.", "REFERENCES ")),
                    ))
            with patch.object(load, "ROOT", root), patch.object(load, "DATA_DIR", data), \
                 redirect_stdout(StringIO()):
                def run():
                    return load.run_load("20266", connection=connection)

                embedding = data / "embeddings/20266/20261101187.json"
                valid_bytes = embedding.read_bytes()
                embedding.unlink()
                assert run()["pending"] == 1
                assert connection.execute("SELECT count(*) FROM source_document").fetchone()[0] == 0
                report["missing_embedding"] = "pending, no database writes"
                embedding.write_bytes(valid_bytes)
                corrupt = json.loads(valid_bytes)
                corrupt["embeddings"][0]["text"] += "잘못된 텍스트"
                embedding.write_text(json.dumps(corrupt))
                assert run()["failed"] == 1
                assert connection.execute("SELECT count(*) FROM source_document").fetchone()[0] == 0
                report["invalid_embedding"] = "text mismatch rejected before database writes"
                embedding.write_bytes(valid_bytes)

                empty = snapshot(connection, [schema])
                original_chunks = moel.upsert_chunks

                def interrupt(cur, *args):
                    original_chunks(cur, *args)
                    # 실제 SQL 오류로 저장점을 롤백합니다.
                    if args[-1].get("chunks") is not None:
                        cur.execute("SELECT 1 / 0")

                with patch.object(moel, "upsert_chunks", side_effect=interrupt):
                    assert run()["failed"] == 1
                assert snapshot(connection, [schema]) == empty
                report["new_load_sql_failure"] = "all seven tables rolled back"

                first = run()
                assert first["completed"] == 1 and first["failed"] == first["pending"] == 0
                assert first["documents"][0]["chunk_count"] == 6
                assert connection.execute("SELECT count(*) FROM document_chunks WHERE is_current").fetchone()[0] == 6
                assert connection.execute("SELECT count(*) FROM document_attachment").fetchone()[0] == 2
                assert connection.execute("SELECT processing_status FROM source_document").fetchone()[0] == "processed"
                assert connection.execute(
                    "SELECT processing_status FROM document_attachment WHERE external_file_key='20261101186'"
                ).fetchone()[0] == "skipped"
                assert connection.execute(
                    "SELECT processing_status FROM document_attachment WHERE external_file_key='20261101187'"
                ).fetchone()[0] == "processed"
                stable = snapshot(connection, [schema])
                report["recovery_and_new_load"] = "WITCC: 1 document, 2 attachments, 6 vector chunks"
                report["non_pdf_status"] = "HWPX skipped; PDF processed; document processed"

                second = run()
                assert first == second
                assert snapshot(connection, [schema]) == stable
                report["repeat"] = "same IDs, rows and embeddings; no duplicate records"

                # 이전 pending/partial 데이터도 재실행하면 완료되며, 오류 시 상태 변경도 롤백합니다.
                connection.execute(
                    "UPDATE document_attachment SET processing_status='pending' "
                    "WHERE external_file_key='20261101186'"
                )
                connection.execute("UPDATE source_document SET processing_status='partial'")
                previous_status = snapshot(connection, [schema])
                with patch.object(moel, "upsert_chunks", side_effect=interrupt):
                    assert run()["failed"] == 1
                assert snapshot(connection, [schema]) == previous_status
                assert run() == first
                assert snapshot(connection, [schema]) == stable
                report["previous_partial_recovery"] = "pending/partial restored after failure; retry changed to skipped/processed"

                raw_path = data / "raw/20266.json"
                raw_bytes = raw_path.read_bytes()
                revised = json.loads(raw_bytes)
                revised["body_text"] += "테스트용 원문 수정"
                raw_path.write_text(json.dumps(revised, ensure_ascii=False))
                with patch.object(moel, "upsert_chunks", side_effect=interrupt):
                    assert run()["failed"] == 1
                assert snapshot(connection, [schema]) == stable
                raw_path.write_bytes(raw_bytes)
                assert run() == first
                report["existing_load_failure_recovery"] = "original body/active chunks restored; retry succeeded"
                assert {p: p.read_bytes() for p in paths} == originals
                report["original_json_files"] = "unchanged"
        finally:
            connection.rollback()
        assert snapshot(connection, schemas) == before
        assert sequences == connection.execute(
            "SELECT schemaname, sequencename, last_value FROM pg_sequences "
            "WHERE schemaname = ANY(%s) ORDER BY 1, 2", (schemas,),
        ).fetchall()
        assert not connection.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s", (schema,)).fetchone()
        report["existing_database"] = "public/legacy row hashes and sequences unchanged"
        report["cleanup"] = "test schema and data rolled back"
        connection.rollback()
    output = PROJECT_ROOT / "data/moel/press/reports/20261118/load_script/report.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("REPORT:", output)


if __name__ == "__main__":
    main()
