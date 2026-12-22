"""명시적으로 실행할 때만 임시 스키마에서 검증합니다. public 데이터는 읽기만 합니다."""
import json
import os
import tempfile
import unittest
from datetime import date, datetime, time
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import numpy as np
import psycopg
from psycopg import sql
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from app.agents.history import past_paragraphs
from app.agents.incident import load_siren
from app.agents.trend_tools import count_sirens
from app.collectors.moel.storage import upload_original
from app.db.moel.press import save_moel_document
from app.db.moel.revision import upsert_publication
from app.db.news.siren_search import link_representative
from app.db.news.standalone import find_standalone_article, read_candidates, store_standalone_article
from app.db.sirens.evidence import EvidenceIndex
from app.db.sirens.images import sync_image_key
from app.db.sirens.insert import store_new_record
from app.db.sirens.law_links import MAX_ATTEMPTS, process_pending_law_links
from app.db.sirens.links import LinkWriter
from app.db.sirens.lookup import is_duplicate
from app.db.sirens.transform import transform_siren
from app.paths import ENV_FILE, PROJECT_ROOT
from app.news.discovery import AccidentNews
from app.news.siren import SEOUL
from app.reports.daily.evidence import _read_standalone_sources
from app.reports.daily.similar_accidents import read_similar_accidents
from app.reports.daily.store import store_daily_report
from app.storage.s3_client import S3BucketSettings
from scripts.moel.press import load, run
from tests.unit.test_report_store import BUNDLE, PAYLOAD
from tests.unit.test_siren_images import S3
from tests.unit.test_siren_pipeline import accident


class IsolatedConnection:
    """앱의 public 명시 쿼리도 이 테스트 전용 스키마로만 보냅니다."""
    def __init__(self, connection, schema):
        self.connection, self.schema = connection, schema
        self.fail = None

    def query(self, query):
        if self.fail and self.fail in " ".join(query.split()):
            self.fail = None
            raise RuntimeError("injected database failure")

        return query.replace("public.", self.schema + ".")

    def execute(self, query, parameters=()):
        return self.connection.execute(self.query(query), parameters)

    def transaction(self):
        return self.connection.transaction()

    def cursor(self, *, row_factory=None):
        return IsolatedCursor(self, row_factory=row_factory)


class IsolatedCursor:
    def __init__(self, connection, *, row_factory=None):
        self.connection = connection
        self.cursor = connection.connection.cursor(row_factory=row_factory)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.cursor.close()

    def execute(self, query, parameters=()):
        return self.cursor.execute(self.connection.query(query), parameters)

    def fetchone(self):
        return self.cursor.fetchone()

    def fetchall(self):
        return self.cursor.fetchall()


@unittest.skipUnless(os.getenv("RUN_ISOLATED_DB_TESTS") == "1", "격리 DB 테스트는 명시적으로 실행합니다.")
class SourceStorageTests(unittest.TestCase):
    TABLES = ("content", "source_feed", "source_document", "document_attachment",
              "content_document", "content_attachment", "document_chunks", "sirens",
              "work_domain", "report", "report_content", "content_domain",
              "accident_types", "content_accident_type", "content_relation", "legal_publication_items")

    def setUp(self):
        load_dotenv(ENV_FILE)
        self.raw = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, connect_timeout=5)
        self.addCleanup(self.raw.close)
        register_vector(self.raw)
        self.before = self.snapshot()
        self.schema = "test_sources_" + uuid4().hex
        self.raw.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        self.addCleanup(self.cleanup_schema)

        for table in self.TABLES:
            self.raw.execute(sql.SQL(
                "CREATE TABLE {}.{} (LIKE public.{} INCLUDING ALL)"
            ).format(sql.Identifier(self.schema), sql.Identifier(table), sql.Identifier(table)))
            # SERIAL 기본값도 public 시퀀스를 사용하지 않도록 분리합니다.
            defaults = self.raw.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema=%s AND table_name=%s AND column_default LIKE 'nextval(%%'",
                (self.schema, table),
            ).fetchall()

            for (column,) in defaults:
                sequence = table + "_" + column + "_test_seq"
                self.raw.execute(sql.SQL("CREATE SEQUENCE {}.{}").format(
                    sql.Identifier(self.schema), sql.Identifier(sequence)))
                self.raw.execute(sql.SQL("ALTER TABLE {}.{} ALTER COLUMN {} SET DEFAULT nextval({})").format(
                    sql.Identifier(self.schema), sql.Identifier(table), sql.Identifier(column),
                    sql.Literal(self.schema + "." + sequence)))

        self.raw.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(self.schema)))
        self.connection = IsolatedConnection(self.raw, self.schema)

    def snapshot(self):
        return {table: self.raw.execute(sql.SQL(
            "SELECT count(*), md5(COALESCE(string_agg(md5(row_to_json(t)::text), '' "
            "ORDER BY md5(row_to_json(t)::text)), '')) FROM public.{} t"
        ).format(sql.Identifier(table))).fetchone() for table in self.TABLES}

    def cleanup_schema(self):
        try:
            self.assertEqual(self.snapshot(), self.before, "public 데이터가 변경됐습니다.")
        finally:
            self.raw.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.schema)))

    def test_real_moel_json_rollback_retry_and_repeat_reuse(self):
        path = next(path for _, path in load.article_paths() if path.is_file())
        original = path.read_bytes()
        client = S3()
        settings = S3BucketSettings("offline-moel", "ap-northeast-2")
        def upload(p, d, f, h):
            return upload_original(p, d, f, h, settings=settings, client=client)
        with patch.object(load, "upload_original", side_effect=upload):
            self.connection.fail = "INSERT INTO document_chunks"
            with self.assertRaises(RuntimeError):
                load.load_article(path, connection=self.connection)
            self.assertEqual(self.connection.execute("SELECT count(*) FROM content").fetchone()[0], 0)
            puts = len(client.puts)
            first = load.load_article(path, connection=self.connection)
            # 격리 데이터에 예전 경로를 넣어 동일 버전 재실행 시 키도 복구되는지 확인합니다.
            self.connection.execute("UPDATE document_attachment SET storage_key='/tmp/old.pdf'")
            self.connection.execute("UPDATE document_chunks SET source_file_key='/tmp/old.pdf'")
            repeated = load.load_article(path, connection=self.connection)
        self.assertEqual(first, repeated)
        self.assertEqual(len(client.puts), puts)
        rows = self.connection.execute(
            "SELECT c.source_file_key, a.storage_key, c.source_sha256, a.sha256 "
            "FROM document_chunks c JOIN document_attachment a USING (attachment_id)"
        ).fetchall()
        self.assertEqual(len(rows), first["chunk_count"])
        self.assertTrue(all(key == stored and key.startswith("moel/press/originals/")
                            and digest == sha for key, stored, digest, sha in rows))
        self.assertEqual(path.read_bytes(), original)

    def test_siren_same_title_sources_and_chunk_sync_rollback_retry(self):
        self.connection.execute("INSERT INTO accident_types (id, name, code) VALUES (1, '떨어짐', 'FALL')")
        with tempfile.TemporaryDirectory() as directory:
            writer = LinkWriter(self.connection, EvidenceIndex(Path(directory)))
            records = [accident("같은 제목", f"https://example.test/{n}.png") for n in range(2)]

            for record in records:
                record["원본이미지"] = f"sirens/originals/{record['id']}/{'a' * 64}.png"
                mapped = transform_siren(record)
                mapped["accident_type_id"] = 1
                with self.connection.transaction():
                    self.assertTrue(store_new_record(self.connection, writer, mapped, np.zeros(1536)))
                self.assertTrue(is_duplicate(self.connection, record["id"], record["이미지링크"], record["제목"]))
                with self.connection.transaction():
                    writer.link_existing(mapped)

            self.assertEqual(self.connection.execute("SELECT count(*) FROM sirens").fetchone()[0], 2)
            rows = self.connection.execute("SELECT source_file_key, source_sha256 FROM document_chunks").fetchall()
            self.assertTrue(all(key.startswith("sirens/originals/") and digest == "a" * 64 for key, digest in rows))
            record = records[0]
            self.connection.execute("UPDATE document_chunks SET source_file_key=NULL, source_sha256=NULL")
            self.connection.execute("UPDATE sirens SET image_key=NULL WHERE id=%s", (record["id"],))
            self.connection.execute("UPDATE document_attachment SET storage_key=NULL")
            self.connection.fail = "UPDATE public.document_chunks"
            with self.assertRaises(RuntimeError), self.connection.transaction():
                sync_image_key(self.connection, record)
            self.assertIsNone(self.connection.execute("SELECT image_key FROM sirens WHERE id=%s",
                                                      (record["id"],)).fetchone()[0])
            with self.connection.transaction():
                self.assertEqual(sync_image_key(self.connection, record), "updated")
            with self.connection.transaction():
                self.assertEqual(sync_image_key(self.connection, record), "unchanged")
            row = self.connection.execute(
                "SELECT source_file_key, source_sha256 FROM document_chunks WHERE content_id="
                "(SELECT content_id FROM sirens WHERE id=%s)", (record["id"],),
            ).fetchone()
            self.assertEqual(row, (record["원본이미지"], "a" * 64))

    def test_siren_list_date_uses_board_registration_and_preserves_card_date(self):
        url = "https://portal.kosha.or.kr/download?atcflNo=fixture&atcflSeq=1"
        record = accident("중대재해 발생 알림", url)
        record.update({"배포날짜": "2026-11-24", "배포시간": "17:00"})
        mapped = transform_siren(record)
        mapped["accident_type_id"] = None

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = root / "sirens/collection/state.json"
            state.parent.mkdir(parents=True)
            state.write_text(json.dumps({
                "images": {"fixture:1": {"source_image_url": url, "post_ids": ["10", "11"]}},
                "posts": {
                    "10": {"source_post": {"frstRegDt": "2026.11.26"}, "lookup_complete": True},
                    "11": {"source_post": {"frstRegDt": "2026.11.27"}, "lookup_complete": True},
                },
            }))
            writer = LinkWriter(self.connection, EvidenceIndex(root))

            with self.connection.transaction():
                self.assertTrue(store_new_record(self.connection, writer, mapped, np.zeros(1536)))

            # 수집 상태 파일이 없는 곳에서 재적재해도 저장한 원본 등록일을 유지합니다.
            writer = LinkWriter(self.connection, EvidenceIndex(root / "empty"))

            with self.connection.transaction():
                writer.link_existing(mapped)

        self.assertEqual(self.connection.execute(
            """
            SELECT (c.content_date AT TIME ZONE 'Asia/Seoul')::date, s.published_date, s.published_time
            FROM sirens s JOIN content c USING (content_id)
            """
        ).fetchone(), (date(2026, 11, 26), date(2026, 11, 24), time(17)))
        self.assertEqual(self.connection.execute(
            """
            SELECT published_date, published_time FROM source_document
            WHERE document_kind='SIREN_POST' ORDER BY published_date
            """
        ).fetchall(), [(date(2026, 11, 26), None), (date(2026, 11, 27), None)])
        subject, _ = load_siren(self.connection, mapped["id"])
        self.assertEqual(subject["published_date"], "2026-11-26")
        self.assertEqual(count_sirens(self.connection, date(2026, 11, 25))[30]["current"], 0)
        self.assertEqual(count_sirens(self.connection, date(2026, 11, 26))[30]["current"], 1)

    def test_report_storage_matches_api_and_refreshes_without_duplicate_items(self):
        from copy import deepcopy

        bundle = deepcopy(BUNDLE)
        payload = deepcopy(PAYLOAD)
        # 실제 배치처럼 보고 대상일(전날)과 발행일을 함께 둡니다.
        bundle["period"] = {"start": "2026-11-10", "end": "2026-11-10", "as_of": "2026-11-11"}
        chunk_id = str(uuid4())

        for record in payload["evidence"].values():
            record["chunks"] = [{**chunk, "chunk_id": chunk_id} for chunk in record["chunks"]]

        bundle["reports"]["M2"]["primary"][0]["fact_citations"][0]["source"] = chunk_id
        bundle["reports"]["M5"]["priorities"] = [{"title": "채광창 덮개 확인"}]
        self.connection.execute(
            """
            INSERT INTO content (content_id, content_type, title, content_date)
            VALUES (10, 'SIREN', '채광창 추락', now()), (50, 'LAW', '시행령 예고', now())
            """
        )
        # LIKE INCLUDING ALL이 복사하지 않는 복합 외래키를 격리 테이블에 명시합니다.
        self.connection.execute(
            """
            ALTER TABLE report_content ADD FOREIGN KEY (chunk_id, document_id)
            REFERENCES document_chunks (chunk_id, document_id)
            """
        )
        self.connection.execute(
            """
            INSERT INTO document_chunks (chunk_id, document_id, content_id, chunk_index, chunk_text, input_hash)
            VALUES (%s, 5, 50, 0, '포상금 지급 대상', 'test')
            """,
            (chunk_id,),
        )
        bundle["analyses"] = {}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "report").mkdir()
            (root / "evidence.json").write_text(json.dumps(payload), encoding="utf-8")
            report = root / "report/reports.json"
            report.write_text(json.dumps(bundle), encoding="utf-8")
            original = store_daily_report(self.connection, root)
            self.assertEqual(original["status"], "stored")

            bundle["insights"] = {"M5": {"insights": [{"text": "추가된 최근 동향"}]}}
            bundle["analyses"] = BUNDLE["analyses"]
            report.write_text(json.dumps(bundle), encoding="utf-8")
            updated = store_daily_report(self.connection, root)
            self.assertEqual(updated["status"], "updated")
            self.assertEqual(updated["report_id"], original["report_id"])
            self.assertEqual(updated["custom_reports"], original["custom_reports"])
            self.assertEqual(store_daily_report(self.connection, root)["status"], "exists")
            pdf_keys = {None: "reports/index.pdf", "M2": "reports/M2.pdf", "M5": "reports/M5.pdf"}
            self.assertEqual(store_daily_report(self.connection, root, pdf_keys=pdf_keys)["status"], "updated")
            self.assertEqual(store_daily_report(self.connection, root, pdf_keys=pdf_keys)["status"], "exists")
            self.assertEqual(store_daily_report(self.connection, root)["status"], "exists")

        stored_keys = dict(self.connection.execute("SELECT domain_code, pdf_key FROM report").fetchall())
        self.assertEqual(stored_keys, pdf_keys)

        rows = self.connection.execute(
            "SELECT domain_code, body_paragraphs FROM report WHERE report_type='CUSTOM' ORDER BY domain_code"
        ).fetchall()
        self.assertEqual([domain for domain, _ in rows], ["M2", "M5"])
        self.assertTrue(all(block["kind"] in {"LEAD", "SECTION", "OTHER"} for _, blocks in rows for block in blocks))
        self.assertTrue(any(block.get("body") == "추가된 최근 동향" for block in rows[1][1]))
        self.assertEqual(self.connection.execute(
            "SELECT count(*), count(DISTINCT content_id) FROM report_content WHERE report_id=%s",
            (updated["report_id"],),
        ).fetchone(), (2, 2))
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            self.connection.execute(
                "UPDATE report_content SET document_id=100 WHERE report_id=%s AND chunk_id=%s",
                (updated["report_id"], chunk_id),
            )

        self.connection.execute(
            """
            UPDATE report SET body_paragraphs = body_paragraphs || '[{"group":"primary","kind":"SECTION"}]'::jsonb
            WHERE report_id=%s
            """,
            (updated["report_id"],),
        )
        history = past_paragraphs(self.connection, date(2026, 11, 12), domain=None)
        self.assertEqual({item["paragraph"]["evidence_id"] for item in history}, {"siren:a", "document:5"})
        analysis = self.connection.execute("SELECT analysis FROM content WHERE content_id=10").fetchone()[0]
        self.assertTrue(analysis.startswith("사고 원인 — "))
        self.assertIn("덮개가 없었을 가능성", analysis)

    def test_press_reload_uses_the_body_preserved_in_the_database_for_preview(self):
        corrected = "안전·보건 점검 결과를 공개합니다."
        article = {"external_id": "12345", "source_url": "https://example.test/press/12345", "title": "점검 결과",
                   "published_date": date(2026, 11, 1), "body_text": corrected, "payload_hash": "a" * 64}
        saved = save_moel_document(load.FEED, article, [], connection=self.connection)
        broken = {**article, "body_text": corrected.replace("·", "？"), "preview": "안전？보건 점검 결과"}

        repeated = save_moel_document(load.FEED, broken, [], connection=self.connection)

        self.assertEqual(repeated, saved)
        self.assertEqual(self.connection.execute(
            "SELECT d.body_text, c.preview FROM source_document d JOIN content_document cd USING(document_id) "
            "JOIN content c USING(content_id) WHERE d.document_id = %s", (saved["document_id"],),
        ).fetchone(), (corrected, corrected))

    def test_publication_reload_refreshes_nonempty_major_changes(self):
        content_id = self.connection.execute(
            "INSERT INTO content (content_type, title, content_date) VALUES ('LAW', '개정', now()) RETURNING content_id",
        ).fetchone()[0]
        fields = {
            "target_name": "업무 시행규칙", "legal_type": "부령", "publication_number": "고용노동부령 제405호",
            "promulgation_date": date(2023, 12, 29), "effective_date": date(2024, 1, 1),
            "amendment_type": "일부개정", "before_text": None, "after_text": None,
        }

        with self.connection.cursor() as cur:
            for changes in ("종전 요지", "신고 서식을 변경함.", None, " "):
                upsert_publication(cur, content_id, {"publication_details": {**fields, "major_changes": changes}})

        self.assertEqual(self.connection.execute(
            "SELECT publication_number, promulgation_date, effective_date, major_changes, before_text, after_text "
            "FROM legal_publication_items WHERE content_id = %s", (content_id,),
        ).fetchone(), ("고용노동부령 제405호", date(2023, 12, 29), date(2024, 1, 1), "신고 서식을 변경함.", None, None))

    def test_new_siren_queues_law_links_and_retries_missing_citations(self):
        for name in ("laws", "law_versions", "law_articles", "content_law_article"):
            table = sql.Identifier(name)
            self.raw.execute(sql.SQL("CREATE TABLE {}.{} (LIKE public.{} INCLUDING ALL)").format(
                sql.Identifier(self.schema), table, table,
            ))

        self.connection.execute("ALTER TABLE content_law_article DROP COLUMN IF EXISTS relation_basis")
        self.assertEqual(process_pending_law_links(self.connection)["status"], "schema_missing")
        self.connection.execute(
            "CREATE TABLE siren_law_link_queue (siren_id uuid PRIMARY KEY, "
            "reference_date date NOT NULL DEFAULT ((now() AT TIME ZONE 'Asia/Seoul')::date), "
            "next_attempt_at timestamptz NOT NULL DEFAULT now())",
        )
        self.assertEqual(process_pending_law_links(self.connection)["status"], "schema_missing")
        migration = (PROJECT_ROOT / "app/db/sirens/law_links.sql").read_text(encoding="utf-8")
        self.connection.execute(migration)

        siren_content = self.connection.execute(
            "INSERT INTO content (content_type,title,content_date) VALUES ('SIREN','작업 사고',now()) RETURNING content_id",
        ).fetchone()[0]
        siren_id = self.connection.execute(
            "INSERT INTO sirens (content_id,description) VALUES (%s,%s) RETURNING id",
            (siren_content, "고소작업대 작업, 이동식 사다리 추락, 안전대 부착설비 관련 사고"),
        ).fetchone()[0]
        self.connection.execute(migration)

        def add_feed(code):
            return self.connection.execute(
                "INSERT INTO source_feed (code,organization,name,dataset_type,list_url) "
                "VALUES (%s,'테스트','테스트','LAW','https://example.test') RETURNING feed_id", (code,),
            ).fetchone()[0]

        def add_document(feed_id, key, kind):
            return self.connection.execute(
                "INSERT INTO source_document (feed_id,external_id,source_url,title,document_kind,processing_status) "
                "VALUES (%s,%s,'https://example.test','테스트 원문',%s,'processed') RETURNING document_id",
                (feed_id, key, kind),
            ).fetchone()[0]

        siren_document = add_document(add_feed("KOSHA_SIRENS"), "siren-card", "SIREN_POST")
        self.connection.execute(
            "INSERT INTO content_document (content_id,document_id,item_key) VALUES (%s,%s,'siren-card')",
            (siren_content, siren_document),
        )
        self.connection.execute(
            "INSERT INTO document_chunks (document_id,content_id,chunk_index,chunk_text,input_hash) "
            "VALUES (%s,%s,0,'「산업안전보건법」 제87조에 따릅니다.','siren-hash')",
            (siren_document, siren_content),
        )
        law_feed = add_feed("LAW_GO_KR_STATUTES")

        def add_law(key, name, numbers):
            self.connection.execute("INSERT INTO laws (law_id,law_name) VALUES (%s,%s)", (key, name))
            self.connection.execute(
                "INSERT INTO law_versions (law_key,law_id,effective_date,full_text_status) "
                "VALUES (%s,%s,'2020-01-01','processed')", (key, key),
            )
            document = add_document(law_feed, key, "law_original")

            for index, article in enumerate(numbers):
                article_id = self.connection.execute(
                    "INSERT INTO law_articles (law_key,article_key,article_order,article_number) "
                    "VALUES (%s,%s,%s,%s) RETURNING id", (key, article, index, article),
                ).fetchone()[0]
                content = self.connection.execute(
                    "INSERT INTO content (content_type,title,content_date) VALUES ('LAW',%s,now()) RETURNING content_id",
                    (name,),
                ).fetchone()[0]
                self.connection.execute(
                    "INSERT INTO content_law_article (content_id,law_article_id) VALUES (%s,%s)", (content, article_id),
                )
                self.connection.execute(
                    "INSERT INTO document_chunks (document_id,content_id,chunk_index,chunk_text,input_hash) "
                    "VALUES (%s,%s,%s,'시행 중인 조문 원문','law-hash')", (document, content, index),
                )

        add_law("safety-rules", "산업안전보건기준에 관한 규칙", ("제186조", "제42조", "제44조"))
        waiting = process_pending_law_links(self.connection)
        self.assertEqual((waiting["deferred"], waiting["related_work"], waiting["source_citation"]), (1, 3, 0))
        self.assertEqual(process_pending_law_links(self.connection)["deferred"], 0)

        add_law("safety-act", "산업안전보건법", ("제87조",))
        self.connection.execute("UPDATE siren_law_link_queue SET next_attempt_at=now() WHERE siren_id=%s", (siren_id,))
        completed = process_pending_law_links(self.connection)
        self.assertEqual((completed["completed"], completed["source_citation"], completed["related_work"]), (1, 1, 0))
        self.assertEqual(process_pending_law_links(self.connection)["completed"], 0)
        self.assertEqual(self.connection.execute(
            "SELECT a.article_number, l.relation_basis FROM content_law_article l JOIN law_articles a ON a.id=l.law_article_id "
            "WHERE l.content_id = %s ORDER BY a.article_number", (siren_content,),
        ).fetchall(), [("제186조", "related_work"), ("제42조", "related_work"), ("제87조", "source_citation")])

        another = self.connection.execute(
            "INSERT INTO content (content_type,title,content_date) VALUES ('SIREN','다른 사고',now()) RETURNING content_id",
        ).fetchone()[0]
        another_id = self.connection.execute(
            "INSERT INTO sirens (content_id,description) VALUES (%s,'산업안전보건법 제999조') RETURNING id",
            (another,),
        ).fetchone()[0]

        for _ in range(MAX_ATTEMPTS - 1):
            self.assertEqual(process_pending_law_links(self.connection)["deferred"], 1)
            self.connection.execute(
                "UPDATE siren_law_link_queue SET next_attempt_at=now() WHERE siren_id=%s", (another_id,),
            )

        self.assertEqual(process_pending_law_links(self.connection)["exhausted"], 1)
        self.assertEqual(process_pending_law_links(self.connection)["exhausted"], 0)
        self.assertEqual(self.connection.execute("SELECT count(*) FROM siren_law_link_queue").fetchone(), (0,))

    def test_similar_accident_sql_accepts_distinct_confined_types_only(self):
        fixtures = (
            ("질식", "ASPHYXIA", "저장탱크 내부에서 설비 정비 중 질식", 0.0),
            ("중독", "POISONING", "맨홀 내부에서 설비 정비 중 중독", 0.1),
            ("중독·질식", "POISONING_ASPHYXIA", "반응기 내부에서 설비 정비 중 질식", 0.2),
            ("떨어짐", "FALL", "탱크 내부에서 설비 정비 중 사다리에서 떨어짐", 0.0),
        )

        with tempfile.TemporaryDirectory() as directory:
            writer = LinkWriter(self.connection, EvidenceIndex(Path(directory)))
            ids = []

            for type_id, (name, code, description, offset) in enumerate(fixtures, 1):
                self.connection.execute("INSERT INTO accident_types (id, name, code) VALUES (%s, %s, %s)",
                                        (type_id, name, code))
                record = accident(name, f"https://example.test/confined-{type_id}.png")
                day = date(2026, 11, 8 - type_id).isoformat()
                record.update(사고날짜=day, 배포날짜=day, 내용=description, 재해유형=name)
                mapped = transform_siren(record)
                mapped["accident_type_id"] = type_id
                vector = np.zeros(1536)
                vector[:2] = (1, offset)

                with self.connection.transaction():
                    self.assertTrue(store_new_record(self.connection, writer, mapped, vector))

                siren_id = self.connection.execute(
                    "SELECT id FROM sirens WHERE source_image_url = %s", (record["이미지링크"],),
                ).fetchone()[0]
                ids.append(siren_id)

            seed = {"siren_id": ids[0], "description": fixtures[0][2], "cause_object": None,
                    "accident_type": fixtures[0][0], "region": None}
            with self.connection.cursor(row_factory=dict_row) as cur:
                similar = read_similar_accidents(cur, [seed], date(2026, 11, 8))

                self.connection.execute(
                    "UPDATE content SET content_date='2026-11-09T00:00:00+09:00' "
                    "WHERE content_id = (SELECT content_id FROM sirens WHERE id=%s)",
                    (ids[2],),
                )
                earlier = read_similar_accidents(cur, [seed], date(2026, 11, 8))

        self.assertEqual([item["siren_id"] for item in similar[ids[0]]], [str(ids[1]), str(ids[2])])
        self.assertEqual([item["siren_id"] for item in earlier[ids[0]]], [str(ids[1])])

    def test_standalone_article_is_deduplicated_and_reused_by_a_later_siren(self):
        evidence = "24일 오전 9시 10분 경기 용인시 모현읍 물류창고에서 작업자가 지게차에 치여 숨졌다."
        day = date(2026, 11, 24)
        facts = AccidentNews(accident_date=day, province="경기", municipality="용인시", locality="모현읍",
                             kind="부딪힘", severity="사망", evidence=evidence)
        article = {"title": "물류창고 하역 중 작업자 사망", "body_text": evidence,
                   "url": "https://example.test/first-publisher", "published_at": datetime(2026, 11, 25, 9, tzinfo=SEOUL)}
        summary = "경기 용인 물류창고에서 하역 중이던 작업자가 지게차에 치여 숨졌다."
        news_id = store_standalone_article(self.connection, article, facts, summary)

        self.assertIsNotNone(news_id)
        self.assertIsNone(store_standalone_article(
            self.connection, {**article, "url": "https://example.test/other-publisher"}, facts, summary,
        ))
        self.assertEqual(self.connection.execute("SELECT count(*) FROM content WHERE content_type='NEWS'").fetchone(), (1,))
        self.assertEqual(self.connection.execute(
            "SELECT body_text, summary, published_date FROM source_document WHERE document_kind='NEWS_ARTICLE'",
        ).fetchone(), (evidence, summary, date(2026, 11, 25)))

        unread = {**article, "url": "https://example.test/new-article"}
        with patch("app.db.news.standalone.read_article", return_value=(None, evidence)) as fetch:
            candidates = list(read_candidates([article, unread], limit=1, connection=self.connection))

        fetch.assert_called_once_with(unread["url"])
        self.assertEqual([item["url"] for item in candidates], [unread["url"]])

        siren = {"accident_date": day, "region": "경기 용인시", "accident_time": time(9, 10),
                 "cause_object": "지게차", "description": "모현읍 물류창고에서 지게차에 치여 사망", "accident_type": "부딪힘"}
        newer = find_standalone_article(self.connection, siren)

        self.assertEqual(newer, news_id)
        self.assertIsNone(find_standalone_article(self.connection, {**siren, "region": "경기 평택시"}))
        with self.connection.transaction():
            source_id = self.connection.execute(
                # 공개 시각을 고정합니다(now()면 테스트를 돌리는 날짜에 따라 결과가 달라짐).
                "INSERT INTO content(content_type,title,content_date) VALUES ('SIREN','사이렌','2026-11-27 09:00+09') "
                "RETURNING content_id",
            ).fetchone()[0]
            self.connection.execute(
                "INSERT INTO sirens(content_id, accident_date, published_date) VALUES (%s, %s, '2026-11-27')",
                (source_id, day),
            )
            link_representative(self.connection, source_id, newer)
        self.assertEqual(self.connection.execute(
            "SELECT source_content_id, related_content_id, relation_type FROM content_relation",
        ).fetchall(), [(source_id, news_id, "REPRESENTATIVE_NEWS")])

        published = date(2026, 11, 25)
        with self.connection.cursor(row_factory=dict_row) as cur:
            earlier = _read_standalone_sources(cur, published, published)
            later = _read_standalone_sources(cur, published, date(2026, 11, 27))

        self.assertEqual([(row["content_id"], row["body_text"]) for row in earlier], [(news_id, evidence)])
        self.assertEqual(later, [])

    def test_pdf_free_articles_rollback_retry_and_repeat(self):
        original = json.loads(next(path for _, path in load.article_paths() if path.is_file()).read_text())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / 'data/moel/press'
            (data / 'raw').mkdir(parents=True)

            for index, extension in enumerate(('', '.hwp', '.hwpx'), 1):
                article = {**original, 'external_id': str(900000 + index), 'attachments': []}

                if extension:
                    article['attachments'] = [dict(external_file_key=str(index),
                        original_filename='원본' + extension, source_url='https://example.test/file' + extension)]

                (data / 'raw' / f'{article["external_id"]}.json').write_text(json.dumps(article))

            with patch.object(load, 'DATA_DIR', data), patch.object(load, 'ROOT', root), \
                 patch.object(run, 'STATE_PATH', data / 'pipeline/state.json'), \
                 patch.object(run, 'LOCK_PATH', data / 'pipeline/state.lock'), \
                 patch.object(load, 'upload_original') as upload, patch.object(run.embed, 'embed_chunks') as embed:
                self.connection.fail = 'INSERT INTO content_document'
                first = run.run_pipeline(skip_collection=True, max_embeddings=0, connection=self.connection)
                self.assertEqual((first['completed'], first['failed']), (2, 1))
                self.assertEqual(self.connection.execute('SELECT count(*) FROM content').fetchone()[0], 2)

                for _ in range(2):
                    result = run.run_pipeline(skip_collection=True, max_embeddings=0, connection=self.connection)
                    self.assertEqual((result['status'], result['completed'] + result['skipped'], result['pending']),
                                     ('success', 3, 0))

                self.assertEqual((result['completed'], result['skipped']), (0, 3))
                upload.assert_not_called()
                embed.assert_not_called()
        self.assertEqual(self.connection.execute('SELECT count(*) FROM content').fetchone()[0], 3)
        self.assertEqual(self.connection.execute('SELECT count(*) FROM document_chunks').fetchone()[0], 0)
        self.assertEqual(self.connection.execute("SELECT count(*) FROM source_document WHERE processing_status='processed'").fetchone()[0], 3)
        self.assertEqual(self.connection.execute("SELECT count(*) FROM document_attachment WHERE processing_status='skipped'").fetchone()[0], 2)
        self.assertEqual(self.connection.execute('SELECT body_text FROM source_document LIMIT 1').fetchone()[0], original['body_text'])

    def test_missing_source_column_fails_preflight(self):
        self.connection.execute('ALTER TABLE document_chunks DROP COLUMN source_file_key')
        with self.assertRaisesRegex(ValueError, 'source_file_key'):
            run.check_database(self.connection)
