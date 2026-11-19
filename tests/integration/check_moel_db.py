"""실제 PostgreSQL에서 격리 스키마·외부 롤백으로 MOEL 적재를 검증합니다.

실행: python -m tests.integration.check_moel_db
임베딩 API를 호출하지 않고 저장된 WITCC 벡터를 사용합니다.
"""
from copy import deepcopy
import hashlib
import json
import os
from uuid import uuid4

from dotenv import load_dotenv
import psycopg
from psycopg import sql
from pgvector.psycopg import register_vector

from app.db.moel import press as moel
from app.paths import PROJECT_ROOT, ENV_FILE


def snapshot(connection, schemas):
    result = {}
    for schema, table in connection.execute(
        "SELECT schemaname, tablename FROM pg_tables WHERE schemaname = ANY(%s) ORDER BY 1, 2",
        (schemas,),
    ):
        result[schema + "." + table] = connection.execute(sql.SQL(
            "SELECT count(*), md5(COALESCE(string_agg(md5(to_jsonb(t)::text), '' "
            "ORDER BY md5(to_jsonb(t)::text)), '')) FROM {}.{} t"
        ).format(sql.Identifier(schema), sql.Identifier(table))).fetchone()
    return result


def main():
    load_dotenv(ENV_FILE)
    report = {}
    schema = "test_moel_" + uuid4().hex
    directory = PROJECT_ROOT / "data/moel/press/reports/20261118/db_load"
    directory.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as connection:
        register_vector(connection)
        schemas = [r[0] for r in connection.execute(
            "SELECT nspname FROM pg_namespace WHERE nspname = 'public' OR nspname LIKE 'legacy_v1_%'"
        )]
        before = snapshot(connection, schemas)
        sequences_before = connection.execute(
            "SELECT schemaname, sequencename, last_value FROM pg_sequences "
            "WHERE schemaname = ANY(%s) ORDER BY 1, 2", (schemas,),
        ).fetchall()
        connection.rollback()
        try:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            connection.execute(sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(schema)))
            tables = ("source_feed", "content", "source_document", "content_document",
                      "document_attachment", "content_attachment", "document_chunks")
            # 미커밋 DDL에 의존하지 않고 실제 적재 대상 구조·인덱스를 복제합니다.
            for table in tables:
                connection.execute(sql.SQL(
                    "CREATE TABLE {} (LIKE public.{} INCLUDING ALL)"
                ).format(sql.Identifier(table), sql.Identifier(table)))
            for table in tables:
                constraints = connection.execute(
                    "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conrelid = %s::regclass AND contype = 'f'",
                    ("public." + table,),
                ).fetchall()
                for name, definition in constraints:
                    definition = definition.replace("REFERENCES public.", "REFERENCES ")
                    connection.execute(sql.SQL("ALTER TABLE {} ADD CONSTRAINT {} {}").format(
                        sql.Identifier(table), sql.Identifier(name), sql.SQL(definition),
                    ))
            raw = json.loads((PROJECT_ROOT / "data/moel/press/raw/20266.json").read_text())
            chunked = json.loads((PROJECT_ROOT / "data/moel/press/chunks/20266/20261101187.json").read_text())
            embedded = json.loads((PROJECT_ROOT / "data/moel/press/embeddings/20266/20261101187.json").read_text())
            vectors = {c["chunk_id"]: c for c in embedded["embeddings"]}
            assert embedded["dimensions"] == moel.EMBEDDING_DIMENSIONS
            chunks = deepcopy(chunked["chunks"])
            for chunk in chunks:
                assert chunk["text"] == vectors[chunk["chunk_id"]]["text"]
                chunk["embedding"] = vectors[chunk["chunk_id"]]["embedding"]
            source = PROJECT_ROOT / "data/moel/press/attachments/20266/20261101187.pdf"
            item = dict(raw["attachments"][next(i for i,a in enumerate(raw["attachments"])
                                              if a["external_file_key"] == "20261101187")])
            item.update(sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                        storage_url=str(source), mime_type="application/pdf", chunks=chunks,
                        embedding_model=embedded["model"], extraction_version="v1")
            feed = dict(code="TEST_MOEL", organization="MOEL", name="테스트 보도자료",
                        dataset_type="MOEL", list_url="https://www.moel.go.kr/news/enews/report/enewsList.do")
            article = deepcopy(raw)
            article["external_id"] = "test_20266"
            article["raw_payload"] = raw

            def save(article=article, attachments=None):
                return moel.save_moel_document(feed, article, [item] if attachments is None else attachments,
                                              connection=connection)

            first = save()
            assert first["chunk_count"] == 6
            assert connection.execute("SELECT count(*) FROM content").fetchone()[0] == 1
            assert connection.execute("SELECT processing_status FROM source_document").fetchone()[0] == 'processed'
            assert connection.execute("SELECT processing_status FROM document_attachment").fetchone()[0] == 'processed'
            assert connection.execute("SELECT count(*) FROM document_chunks WHERE source_file_key = %s AND vector_dims(embedding) = 1536", (str(source),)).fetchone()[0] == 6
            report["new_document"] = "WITCC: 1 document, 1 attachment, 6 chunks"
            original = snapshot(connection, [schema])
            second = save()
            assert first == second
            assert snapshot(connection, [schema]) == original
            report["repeat"] = "same IDs, counts, text and vectors"

            changed_vectors = deepcopy(item)
            changed_vectors["chunks"][0]["embedding"] = [0.2] * 1536
            save(attachments=[changed_vectors])
            assert snapshot(connection, [schema]) == original
            report["existing_vectors"] = "not overwritten on repeat"

            metadata_only = deepcopy(item)
            for chunk in metadata_only["chunks"]:
                chunk["input_hash"] = "metadata-change"
            metadata_result = save(attachments=[metadata_only])
            assert connection.execute("SELECT count(*) FROM document_chunks").fetchone()[0] == 12
            assert connection.execute("SELECT count(*) FROM document_chunks WHERE is_current").fetchone()[0] == 6
            assert not (set(first["chunk_ids"].values()) & set(metadata_result["chunk_ids"].values()))
            report["same_source_uuid_new_hash"] = "no UUID conflict; previous version preserved"
            metadata_snapshot = snapshot(connection, [schema])
            assert metadata_result == save(attachments=[metadata_only])
            assert snapshot(connection, [schema]) == metadata_snapshot

            modified = deepcopy(metadata_only)
            for chunk in modified["chunks"]:
                chunk["input_hash"] = "body-change"
            modified["chunks"][0]["text"] += "\n테스트용 수정 본문"
            modified["chunks"][0]["embedding"] = [0.3] * 1536
            new_article = deepcopy(article)
            new_article["body_text"] += "\n테스트용 수정 본문"
            updated = save(new_article, [modified])
            assert connection.execute("SELECT count(*) FROM document_chunks").fetchone()[0] == 18
            assert connection.execute("SELECT count(*) FROM document_chunks WHERE is_current").fetchone()[0] == 6
            assert str(connection.execute("SELECT chunk_id FROM document_chunks WHERE chunk_text LIKE %s", ('%테스트용 수정 본문',)).fetchone()[0]) in updated["chunk_ids"].values()
            assert connection.execute("SELECT count(*) FROM document_chunks WHERE chunk_id = ANY(%s::uuid[]) AND NOT is_current", (list(first["chunk_ids"].values()),)).fetchone()[0] == 6
            report["body_revision"] = "18 total / 6 current; original IDs and evidence retained"

            # 이전 버전으로 돌아가도 새 행을 만들지 않고 해당 버전만 재활성화합니다.
            assert save() == first
            assert connection.execute("SELECT count(*) FROM document_chunks").fetchone()[0] == 18
            report["reactivation"] = "original six database UUIDs reused"
            stable = snapshot(connection, [schema])

            wrong_model = deepcopy(item)
            wrong_model["embedding_model"] = "text-embedding-3-large"
            try:
                save(attachments=[wrong_model])
            except ValueError:
                pass
            else:
                raise AssertionError("model change must be rejected")
            assert snapshot(connection, [schema]) == stable
            report["model_mismatch"] = "rejected, transaction rolled back"

            # 1번 첨부 저장 후 2번 첨부가 DB NOT NULL 제약으로 실패하도록 주입합니다.
            bad = deepcopy(item)
            bad["external_file_key"] = "bad"
            bad["extraction_version"] = None
            for chunk in bad["chunks"]:
                chunk["chunk_id"] = str(uuid4())
            fresh = deepcopy(article)
            fresh["external_id"] = "must_rollback"
            try:
                save(fresh, [item, bad])
            except psycopg.errors.NotNullViolation:
                pass
            else:
                raise AssertionError("DB error expected")
            assert snapshot(connection, [schema]) == stable
            report["rollback_new"] = "document/content/attachment/chunks all rolled back"

            pending = deepcopy(modified)
            for chunk in pending["chunks"]:
                chunk["input_hash"] = "rollback-change"
            try:
                save(new_article, [pending, bad])
            except psycopg.errors.NotNullViolation:
                pass
            else:
                raise AssertionError("DB error expected")
            assert snapshot(connection, [schema]) == stable
            report["rollback_existing"] = "body, vectors and is_current restored"
            assert save() == first
            report["retry_after_rollback"] = "success on the same connection"

            # 미처리 첨부는 pending, 원문은 partial; chunks=None은 기존 청크를 유지합니다.
            incomplete = dict(external_file_key="pending", source_url="https://example.com/pending.pdf")
            save(attachments=[item, incomplete])
            assert connection.execute("SELECT processing_status FROM source_document").fetchone()[0] == 'partial'
            assert connection.execute("SELECT processing_status FROM document_attachment WHERE external_file_key='pending'").fetchone()[0] == 'pending'
            active_before = connection.execute("SELECT chunk_id FROM document_chunks WHERE is_current ORDER BY chunk_id").fetchall()
            meta = deepcopy(item)
            del meta["chunks"]
            save(attachments=[meta])
            assert connection.execute("SELECT chunk_id FROM document_chunks WHERE is_current ORDER BY chunk_id").fetchall() == active_before
            report["partial_and_metadata_only"] = "pending/partial statuses; active chunks preserved"
        finally:
            connection.rollback()
        after = snapshot(connection, schemas)
        assert before == after
        sequences_after = connection.execute(
            "SELECT schemaname, sequencename, last_value FROM pg_sequences "
            "WHERE schemaname = ANY(%s) ORDER BY 1, 2", (schemas,),
        ).fetchall()
        assert sequences_before == sequences_after
        assert not connection.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s", (schema,)).fetchone()
        report["existing_data"] = "all public/legacy table row hashes and sequence values unchanged"
        report["test_cleanup"] = "test schema and all test data rolled back"
        connection.rollback()
    output = directory / "report.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("REPORT:", output)


if __name__ == "__main__":
    main()
