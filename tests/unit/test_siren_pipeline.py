import json
import tempfile
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app.collectors.kosha.collector import CollectionResult
from app.db.sirens import insert
from app.ocr import pipeline
from app.ocr.local import ENGINE
from app.ocr.structure import SirenData
from scripts.sirens import run


def accident(title="검증 사고", source="https://example.test/card.png"):
    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, source)),
        "제목": title,
        "업종": "건설업",
        "재해유형": "떨어짐",
        "사고날짜": "2026-11-04",
        "사고시간": "14:24",
        "배포날짜": "2026-11-05",
        "배포시간": "17:00",
        "내용": "'26년 11월 4일(수) 14:24경 작업 중 떨어져 사망",
        "예방대책": ["안전난간을 설치합니다.", "안전대를 착용합니다."],
        "이미지링크": source,
    }


class Cursor:
    def __init__(self, *, row=None, rows=None, rowcount=0):
        self.row = row
        self.rows = rows or []
        self.rowcount = rowcount

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class Database:
    """실제 DB 없이 트랜잭션과 중복 조회를 검증합니다."""
    def __init__(self):
        self.records = {}
        self.pending = {}
        self.types = [(1, "떨어짐")]
        self.fail_on_insert = None
        self.insert_attempts = 0
        self.contents = {}
        self.pending_contents = {}
        self.next_content_id = 1
        self.depth = 0

    def __enter__(self):
        self.pending = {}
        return self

    def __exit__(self, error_type, error, traceback):
        if error_type is None:
            self.commit()
        else:
            self.pending.clear()
            self.pending_contents.clear()

    def execute(self, sql, parameters=()):
        statement = " ".join(sql.split())

        if statement.startswith("SELECT pg_advisory_xact_lock"):
            return Cursor()

        if statement.startswith("SELECT 1 FROM public.sirens"):
            record_id, source = parameters

            for record in [*self.records.values(), *self.pending.values()]:
                if (
                    record["id"] == record_id
                    or record["source"] == source
                ):
                    return Cursor(row=(1,))

            return Cursor()

        if statement.startswith("SELECT id, name FROM public.accident_types"):
            return Cursor(rows=self.types)

        if statement.startswith("INSERT INTO public.sirens"):
            self.insert_attempts += 1

            if self.insert_attempts == self.fail_on_insert:
                raise RuntimeError("검증용 INSERT 실패")

            record_id = parameters[0]

            if record_id in self.records or record_id in self.pending:
                return Cursor(rowcount=0)

            self.pending[record_id] = {
                "id": record_id,
                "title": parameters[1],
                "accident_type_id": parameters[3],
                "description": parameters[8],
                "source": parameters[10],
                "image_key": parameters[11],
                "vector": parameters[12],
            }

            return Cursor(rowcount=1)

        raise AssertionError(f"예상하지 못한 SQL: {statement}")

    def commit(self):
        self.contents.update(self.pending_contents)
        self.pending_contents.clear()
        self.records.update(self.pending)
        self.pending.clear()

    @contextmanager
    def transaction(self):
        pending = self.pending.copy()
        contents = self.pending_contents.copy()
        self.depth += 1
        try:
            yield
        except BaseException:
            self.pending = pending
            self.pending_contents = contents
            raise
        else:
            if self.depth == 1:
                self.commit()
        finally:
            self.depth -= 1


class Writer:
    def __init__(self, connection):
        self.connection = connection

    def create_content(self, accident):
        content_id = self.connection.next_content_id
        self.connection.next_content_id += 1
        self.connection.pending_contents[content_id] = accident["id"]
        return content_id

    def link_record(self, accident, **kwargs):
        pass

    def link_existing(self, accident):
        return False


class DatabaseInsertTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name) / "structured"
        self.directory.mkdir()
        self.database = Database()

        patches = [
            patch.object(insert, "STRUCTURED_DIR", self.directory),
            patch.object(insert, "register_vector"),
            patch.object(insert, "require_schema_ready"),
            patch.object(insert, "LinkWriter", Writer),
            patch.object(insert.psycopg, "connect", return_value=self.database),
            patch.dict("os.environ", {"DATABASE_URL": "offline-test"}),
        ]

        for active_patch in patches:
            active_patch.start()
            self.addCleanup(active_patch.stop)

    def write_accident(self, filename, data):
        (self.directory / filename).write_text(
            json.dumps(data, ensure_ascii=False),
            encoding="utf-8",
        )

    def test_new_record_is_embedded_once_and_duplicates_are_not_reinserted(self):
        data = accident()
        self.write_accident("first.json", data)
        self.write_accident("duplicate.json", data)

        with patch.object(
            insert,
            "embed_new_accidents",
            return_value=np.zeros((1, 1536)),
        ) as embed:
            first = insert.main()
            second = insert.main()

        self.assertEqual(first["inserted"], 1)
        self.assertEqual(first["duplicates"], 1)
        self.assertEqual(second["inserted"], 0)
        self.assertEqual(second["duplicates"], 2)
        self.assertEqual(len(self.database.records), 1)
        embed.assert_called_once()

    def test_same_title_different_sources_are_both_inserted_and_reused(self):
        self.write_accident("first.json", accident("same", "https://example.test/first.png"))
        self.write_accident("second.json", accident("same", "https://example.test/second.png"))
        with patch.object(insert, "embed_new_accidents", return_value=np.zeros((1, 1536))) as embed:
            self.assertEqual(insert.main()["inserted"], 2)
            self.assertEqual(insert.main()["duplicates"], 2)
        self.assertEqual(len(self.database.records), 2)
        self.assertEqual(embed.call_count, 2)

    def test_uploaded_original_url_is_inserted_and_local_path_is_rejected_when_required(self):
        data = accident()
        data["원본이미지"] = "downloaded_cards/card.png"
        self.write_accident("first.json", data)
        with patch.object(insert, "embed_new_accidents", return_value=np.zeros((1, 1536))) as embed:
            rejected = insert.main(require_image_key=True)
            self.assertEqual(rejected["failed"], 1)
            embed.assert_not_called()
            data["원본이미지"] = f"sirens/originals/{data['id']}/{'a' * 64}.png"
            self.write_accident("first.json", data)
            accepted = insert.main(require_image_key=True)
        self.assertEqual(accepted["inserted"], 1)
        self.assertEqual(self.database.records[data["id"]]["image_key"], data["원본이미지"])

    def test_unverified_uploaded_url_is_excluded_without_embedding_or_db_insert(self):
        data = accident()
        data["원본이미지"] = "https://cdn.test/no-longer-present.png"
        self.write_accident("first.json", data)
        with patch.object(insert, "embed_new_accidents") as embed:
            result = insert.main(require_image_key=True, allowed_files=set())
        self.assertEqual(result["upload_skipped"], 1)
        embed.assert_not_called()
        self.assertEqual(self.database.records, {})

    def test_invalid_vector_count_or_dimension_or_nan_never_reaches_insert(self):
        self.write_accident("first.json", accident())

        for vectors in [
            np.zeros((0, 1536)),
            np.zeros((1, 1024)),
            np.zeros((1, 768)),
            np.full((1, 1536), np.nan),
        ]:
            with self.subTest(shape=vectors.shape):
                with patch.object(insert, "embed_new_accidents", return_value=vectors):
                    self.assertEqual(insert.main(max_attempts=10)["failed"], 1)

        self.assertEqual(self.database.insert_attempts, 0)
        self.assertEqual(self.database.records, {})

    def test_unregistered_type_is_detected_before_embedding(self):
        self.write_accident("first.json", accident())
        self.database.types = []

        with patch.object(insert, "embed_new_accidents") as embed:
            result = insert.main()
            self.assertEqual(result["failed"], 1)
            self.assertEqual(result["errors"][0]["reason"], "unregistered_accident_type")

            embed.assert_not_called()

    def test_estimated_type_matches_registered_base_and_preserves_json_and_embedding_text(self):
        data = accident()
        data["재해유형"] = "질식(추정)"
        data["내용"] = "작업 중 질식으로 추정되는 사고 발생."
        self.database.types = [(9, "질식")]
        self.write_accident("estimated.json", data)
        path = self.directory / "estimated.json"
        before = path.read_bytes()
        with patch.object(insert, "embed_new_accidents", return_value=np.zeros((1, 1536))) as embed:
            summary = insert.main()
        self.assertEqual((summary["inserted"], summary["failed"]), (1, 0))
        row = self.database.records[data["id"]]
        self.assertEqual(row["accident_type_id"], 9)
        self.assertEqual(row["description"], data["내용"])
        self.assertEqual(path.read_bytes(), before)
        embed.assert_called_once_with([{"재해유형": "질식(추정)", "내용": data["내용"]}])

    def test_unregistered_estimated_type_fails_before_embedding(self):
        data = accident()
        data["재해유형"] = "질식(추정)"
        self.write_accident("estimated.json", data)
        with patch.object(insert, "embed_new_accidents") as embed:
            result = insert.main()
        self.assertEqual(result["failed"], 1)
        embed.assert_not_called()

    def test_insert_failure_preserves_committed_records_and_rolls_back_parent(self):
        self.write_accident("first.json", accident())
        self.write_accident(
            "second.json",
            accident("다른 사고", "https://example.test/second.png"),
        )
        self.database.fail_on_insert = 2

        self.write_accident("third.json", accident("마지막 사고", "https://example.test/third.png"))
        with patch.object(insert, "embed_new_accidents", return_value=np.zeros((1, 1536))):
            result = insert.main()
        self.assertEqual((result["inserted"], result["failed"]), (2, 1))
        self.assertEqual(len(self.database.records), 2)
        self.assertEqual(set(self.database.contents.values()), set(self.database.records))
        self.assertEqual(self.database.pending, {})
        self.assertEqual(self.database.pending_contents, {})

    def test_invalid_types_and_malformed_json_do_not_block_valid_records(self):
        for name, kind in [("a-null", None), ("b-unknown", "미등록유형")]:
            data = accident(name, f"https://example.test/{name}.png")
            data["재해유형"] = kind
            self.write_accident(name + ".json", data)

        (self.directory / "c-broken.json").write_text("{broken")
        self.write_accident("d-valid.json", accident())
        with patch.object(insert, "embed_new_accidents", return_value=np.zeros((1, 1536))) as embed:
            result = insert.main()
        self.assertEqual((result["inserted"], result["failed"]), (1, 3))
        self.assertEqual(len(self.database.records), 1)
        embed.assert_called_once()

    def test_link_failure_rolls_back_siren_and_parent_then_continues(self):
        self.write_accident("a.json", accident())
        self.write_accident("b.json", accident("다른 사고", "https://example.test/b.png"))
        with patch.object(Writer, "link_record", side_effect=[RuntimeError("secret=private"), None]), \
             patch.object(insert, "embed_new_accidents", return_value=np.zeros((1, 1536))):
            result = insert.main()
        self.assertEqual((result["inserted"], result["failed"]), (1, 1))
        self.assertEqual(set(self.database.contents.values()), set(self.database.records))
        history = self.directory.parent / "failures/insert.json"
        self.assertNotIn("secret=private", history.read_text())

    def test_embedding_failure_is_isolated(self):
        self.write_accident("a.json", accident())
        self.write_accident("b.json", accident("다른 사고", "https://example.test/b.png"))
        with patch.object(insert, "embed_new_accidents", side_effect=[RuntimeError("model"), np.zeros((1, 1536))]):
            result = insert.main()
        self.assertEqual((result["inserted"], result["failed"]), (1, 1))

    def test_insert_retries_are_persistent_and_corrected_json_is_retried(self):
        data = accident()
        data["재해유형"] = None
        self.write_accident("a.json", data)
        with patch.object(insert, "embed_new_accidents", return_value=np.zeros((1, 1536))) as embed:
            self.assertEqual(insert.main(max_attempts=1)["failed"], 1)
            self.assertEqual(insert.main(max_attempts=1)["held"], 1)
            embed.assert_not_called()
            data["재해유형"] = "떨어짐"
            self.write_accident("a.json", data)
            self.assertEqual(insert.main(max_attempts=1)["inserted"], 1)
        self.assertEqual(json.loads((self.directory.parent / "failures/insert.json").read_text()), {})

    def test_already_inserted_record_clears_old_hold_without_embedding(self):
        data = accident()
        self.write_accident("a.json", data)
        with patch.object(insert, "embed_new_accidents", side_effect=RuntimeError("model")) as embed:
            self.assertEqual(insert.main(max_attempts=1)["failed"], 1)
            self.database.records[data["id"]] = {
                "id": data["id"], "source": data["이미지링크"], "title": data["제목"],
            }
            result = insert.main(max_attempts=1)
        self.assertEqual((result["duplicates"], result["held"]), (1, 0))
        embed.assert_called_once()
        self.assertEqual(json.loads((self.directory.parent / "failures/insert.json").read_text()), {})

    def test_explicit_retry_releases_insert_hold(self):
        self.write_accident("a.json", accident())
        with patch.object(insert, "embed_new_accidents", side_effect=RuntimeError("model")) as embed:
            self.assertEqual(insert.main(max_attempts=1)["failed"], 1)
            self.assertEqual(insert.main(max_attempts=1)["held"], 1)
            self.assertEqual(insert.main(max_attempts=1, retry_failed=True)["failed"], 1)
        self.assertEqual(embed.call_count, 2)


class OCRSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.database = Database()
        self.image = self.root / "card.png"
        self.image.write_bytes(b"offline-image")
        self.item = {
            "local_image_path": str(self.image),
            "source_image_url": "https://example.test/card.png",
        }
        self.raw = {"engine": ENGINE, "images": []}
        self.result = SirenData.model_validate(accident("card"))
        patches = {
            "OUTPUT_DIR": self.root / "structured",
            "RAW_DIR": self.root / "raw_local",
        }

        for name, value in patches.items():
            active = patch.object(pipeline, name, value)
            active.start()
            self.addCleanup(active.stop)

        for name, value in [
            ("open_siren_database", self.database),
            ("get_downloaded_images", [self.item]),
            ("run_local_ocr", self.raw),
            ("structure_ocr", self.result),
        ]:
            active = patch.object(pipeline, name, return_value=value)
            setattr(self, name, active.start())
            self.addCleanup(active.stop)

        active = patch.object(pipeline, "prepare_local_ocr", side_effect=lambda raw, image: raw)
        active.start()
        self.addCleanup(active.stop)

    def test_db_duplicate_by_each_identity_skips_ocr_and_llm_without_structured_cache(self):
        for identity in ("id", "source"):
            with self.subTest(identity=identity):
                row = {"id": str(uuid.uuid4()), "source": "other", "title": "other"}
                values = accident("card")
                row[identity] = {"id": values["id"], "source": self.item["source_image_url"], "title": "card"}[identity]
                self.database.records = {row["id"]: row}
                summary = pipeline.main()
                self.assertEqual((summary["duplicates"], summary["skipped"]), (1, 1))
                self.assertEqual(summary["processed"], 0)

        self.run_local_ocr.assert_not_called()
        self.structure_ocr.assert_not_called()

    def test_title_only_match_does_not_skip_ocr(self):
        self.database.records = {"other": {"id": "other", "source": "other", "title": "card"}}
        summary = pipeline.main()
        self.assertEqual((summary["duplicates"], summary["succeeded"]), (0, 1))
        self.run_local_ocr.assert_called_once()

    def test_db_lookup_failure_blocks_ocr_and_llm(self):
        with patch.object(self.database, "execute", side_effect=RuntimeError("DB unavailable")):
            with self.assertRaises(RuntimeError):
                pipeline.main()
        self.run_local_ocr.assert_not_called()
        self.structure_ocr.assert_not_called()

    def test_db_candidates_are_passed_to_structure(self):
        self.database.types = [(10, "떨어짐"), (20, "부딪힘")]
        self.assertEqual(pipeline.main()["succeeded"], 1)
        self.structure_ocr.assert_called_once_with(self.raw, accident_types=["떨어짐", "부딪힘"])

    def test_raw_cache_skips_ocr(self):
        directory = self.root / "raw_local"
        directory.mkdir()
        (directory / "card.json").write_text(json.dumps(self.raw))
        self.assertEqual(pipeline.main()["succeeded"], 1)
        self.run_local_ocr.assert_not_called()
        self.structure_ocr.assert_called_once()

    def test_structure_failures_are_persistent_held_and_explicitly_retried(self):
        self.structure_ocr.side_effect = RuntimeError("api_key=private")
        self.assertEqual(pipeline.main()["failed"], 1)
        self.assertEqual(pipeline.main()["failed"], 1)
        self.assertEqual(pipeline.main()["failed"], 1)
        held = pipeline.main()
        self.assertEqual((held["failed"], held["held"]), (0, 1))
        self.assertEqual(self.structure_ocr.call_count, 3)
        self.run_local_ocr.assert_called_once()
        history = self.root / "failures/ocr.json"
        saved = json.loads(history.read_text())[self.item["source_image_url"]]
        self.assertEqual((saved["attempts"], saved["stage"]), (3, "structure"))
        self.assertNotIn("api_key=private", history.read_text())
        self.structure_ocr.side_effect = None
        self.assertEqual(pipeline.main(retry_failed=True)["succeeded"], 1)
        self.assertEqual(json.loads(history.read_text()), {})

    def test_corrupt_failure_history_does_not_reset_or_call_paid_api(self):
        directory = self.root / "failures"
        directory.mkdir()
        path = directory / "ocr.json"
        path.write_text('{"invalid": {"attempts": "three"}}')
        with self.assertRaisesRegex(ValueError, "손상"):
            pipeline.main()
        self.run_local_ocr.assert_not_called()
        self.structure_ocr.assert_not_called()
        self.assertEqual(path.read_text(), '{"invalid": {"attempts": "three"}}')

    def test_held_image_does_not_consume_processing_limit(self):
        self.structure_ocr.side_effect = RuntimeError("invalid")
        pipeline.main(max_attempts=1)
        second = self.root / "second.png"
        second.write_bytes(b"second")
        self.get_downloaded_images.return_value = [self.item, {
            "local_image_path": str(second), "source_image_url": "https://example.test/second.png",
        }]
        self.structure_ocr.side_effect = None
        summary = pipeline.main(max_attempts=1, max_images=1)
        self.assertEqual((summary["held"], summary["succeeded"], summary["processed"]), (1, 1, 1))

    def test_estimated_type_is_saved_with_original_label_and_description(self):
        self.database.types = [(9, "질식")]
        self.structure_ocr.return_value = self.result.model_copy(update={
            "재해유형": "질식(추정)", "내용": "질식이 추정되는 사고 발생.",
        })
        result = pipeline.main()
        self.assertEqual((result["succeeded"], result["failed"]), (1, 0))
        saved = json.loads((self.root / "structured/card.json").read_text())
        self.assertEqual(saved["재해유형"], "질식(추정)")
        self.assertEqual(saved["내용"], "질식이 추정되는 사고 발생.")

    def test_invalid_type_fails_only_that_image(self):
        second = self.root / "second.png"
        second.write_bytes(b"second")
        self.get_downloaded_images.return_value = [self.item, {
            "local_image_path": str(second), "source_image_url": "https://example.test/second.png",
        }]
        invalid = self.result.model_copy(update={"재해유형": "미등록"})
        self.structure_ocr.side_effect = [invalid, self.result]
        summary = pipeline.main()
        self.assertEqual((summary["failed"], summary["succeeded"]), (1, 1))
        self.assertFalse((self.root / "structured/card.json").exists())
        self.assertTrue((self.root / "structured/second.json").exists())


class PipelineTests(unittest.TestCase):
    def setUp(self):
        for name in ("process_pending_news", "process_pending_law_links", "collect_recent_news", "collect_recent_verdicts"):
            patcher = patch.object(run, name, return_value={"status": "success"})
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_regular_batch_processes_law_links_and_both_news_stages_after_insert(self):
        stages = []
        with patch.object(run, "collect_sirens", return_value=CollectionResult(db_status="read_only_ok")), \
             patch.object(run, "run_ocr", return_value={"failed": 0, "held": 0}), \
             patch.object(run, "run_insert", side_effect=lambda **_: stages.append("insert") or {"failed": 0, "held": 0}):
            run.process_pending_law_links.side_effect = lambda: stages.append("laws") or {"status": "success"}
            run.process_pending_news.side_effect = lambda: stages.append("representative") or {"status": "success"}
            run.collect_recent_news.side_effect = lambda: stages.append("standalone") or {"status": "partial"}
            run.collect_recent_verdicts.side_effect = lambda: stages.append("verdicts") or {"status": "success"}

            summary = run.run_pipeline()

        self.assertEqual(stages, ["insert", "laws", "representative", "standalone", "verdicts"])
        self.assertEqual(summary["verdict_news"]["status"], "success")
        self.assertEqual(summary["law_links"]["status"], "success")
        self.assertEqual(summary["standalone_news"]["status"], "partial")
        self.assertEqual(summary["status"], "partial")

    def test_missing_law_migration_does_not_fail_the_regular_batch(self):
        run.process_pending_law_links.return_value = {"status": "schema_missing"}
        with patch.object(run, "pipeline_lock"), patch.object(run, "check_database_schema"), \
             patch.object(run, "collect_sirens", return_value=CollectionResult(db_status="read_only_ok")), \
             patch.object(run, "run_ocr", return_value={"failed": 0, "held": 0}), \
             patch.object(run, "run_insert", return_value={"failed": 0, "held": 0}):
            outcome = run.main([])

        self.assertEqual(outcome, 0)
        run.process_pending_news.assert_called_once()
        run.collect_recent_news.assert_called_once()
        run.collect_recent_verdicts.assert_called_once()

    def test_failed_structure_reuses_ocr_then_resumes_through_embedding_and_db(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image = root / "card.png"
            image.touch()
            output = root / "structured"
            raw_directory = root / "raw_local"
            database = Database()
            data = accident("card")
            structured = SirenData.model_validate(data)

            downloaded = [{
                "local_image_path": str(image),
                "source_image_url": data["이미지링크"],
            }]

            collection = CollectionResult(db_status="read_only_ok")
            raw = {"engine": ENGINE, "images": []}

            with patch.object(run, "collect_sirens", return_value=collection), \
                 patch.object(pipeline, "get_downloaded_images", return_value=downloaded), \
                 patch.object(pipeline, "OUTPUT_DIR", output), \
                 patch.object(pipeline, "RAW_DIR", raw_directory), \
                 patch.object(pipeline, "run_local_ocr", return_value=raw) as ocr, \
                 patch.object(pipeline, "prepare_local_ocr", side_effect=lambda raw, image: raw), \
                 patch.object(pipeline, "structure_ocr") as structure, \
                 patch.object(insert, "STRUCTURED_DIR", output), \
                 patch.object(insert, "register_vector"), \
                 patch.object(insert, "require_schema_ready"), \
                 patch.object(insert, "LinkWriter", Writer), \
                 patch.object(insert.psycopg, "connect", return_value=database), \
                 patch.object(insert, "embed_new_accidents", return_value=np.zeros((1, 1536))) as embed, \
                 patch.dict("os.environ", {"DATABASE_URL": "offline-test"}):

                # 1. 구조화 실패는 완료로 표시하지 않고 OCR 캐시를 남깁니다.
                structure.side_effect = ValueError("날짜 판독 실패")
                failed = run.run_pipeline(max_downloads=1, max_ocr=1)

                self.assertEqual(failed["status"], "partial")
                self.assertEqual(failed["database"]["inserted"], 0)
                self.assertTrue((raw_directory / "card.json").exists())

                # 2. 재실행하면 OCR을 반복하지 않고 DB까지 이어갑니다.
                structure.side_effect = None
                structure.return_value = structured
                resumed = run.run_pipeline(max_downloads=1, max_ocr=1)
                repeated = run.run_pipeline(max_downloads=1, max_ocr=1)

                self.assertEqual(resumed["database"]["inserted"], 1)
                self.assertEqual(repeated["database"]["inserted"], 0)
                self.assertEqual(len(database.records), 1)
                ocr.assert_called_once()
                embed.assert_called_once()

    def test_unavailable_db_stops_before_paid_processing(self):
        collection = CollectionResult(status="failed", db_status="unavailable")

        with patch.object(run, "collect_sirens", return_value=collection), \
             patch.object(run, "run_ocr") as ocr, \
             patch.object(run, "run_insert") as database:

            with self.assertRaisesRegex(RuntimeError, "DB 중복 확인"):
                run.run_pipeline()

            ocr.assert_not_called()
            database.assert_not_called()

    def test_failed_or_held_processing_returns_exit_one_and_forwards_retry_options(self):
        for step in ("ocr", "database"):
            for outcome in ("failed", "held"):
                with self.subTest(step=step, outcome=outcome), tempfile.TemporaryDirectory() as temporary:
                    ocr = {"failed": 0, "held": 0}
                    database = {"failed": 0, "held": 0}
                    (ocr if step == "ocr" else database)[outcome] = 1
                    with patch.object(run, "LOCK_PATH", Path(temporary) / "lock"), \
                         patch.object(run, "check_database_schema"), \
                         patch.object(run, "collect_sirens", return_value=CollectionResult(db_status="read_only_ok")), \
                         patch.object(run, "run_ocr", return_value=ocr) as process, \
                         patch.object(run, "run_insert", return_value=database) as store:
                        code = run.main(["--max-attempts", "5", "--retry-failed", "--max-ocr", "1"])
                    self.assertEqual(code, 1)
                    process.assert_called_once_with(max_images=1, max_attempts=5, retry_failed=True)
                    store.assert_called_once_with(max_attempts=5, retry_failed=True)

    def test_collection_failure_still_processes_pending_images_and_returns_partial(self):
        collection = CollectionResult(db_status="read_only_ok", status="failed", errors=[{"code": "network"}])
        with patch.object(run, "collect_sirens", return_value=collection), \
             patch.object(run, "run_ocr", return_value={"failed": 0, "held": 0}) as process, \
             patch.object(run, "run_insert", return_value={"failed": 0, "held": 0}) as store:
            self.assertEqual(run.run_pipeline()["status"], "partial")
        process.assert_called_once()
        store.assert_called_once()

    def test_invalid_retry_limit_is_rejected_before_collection(self):
        with patch.object(run, "collect_sirens") as collect:
            with self.assertRaises(SystemExit) as error:
                run.main(["--max-attempts", "0"])
        self.assertEqual(error.exception.code, 2)
        collect.assert_not_called()

    def test_ocr_limit_keeps_remaining_images_pending(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            downloaded = [{"local_image_path": str(root / "card.png")}]

            with patch.object(pipeline, "get_downloaded_images", return_value=downloaded), \
                 patch.object(pipeline, "OUTPUT_DIR", root / "structured"), \
                 patch.object(pipeline, "RAW_DIR", root / "raw_local"), \
                 patch.object(pipeline, "run_local_ocr") as ocr:

                result = pipeline.main(max_images=0)

            self.assertEqual(result["processed"], 0)
            self.assertEqual(result["deferred"], 1)
            ocr.assert_not_called()

    def test_parallel_pipeline_run_is_rejected_and_lock_is_released(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(run, "LOCK_PATH", Path(temporary) / "pipeline.lock"):
                with run.pipeline_lock():
                    with self.assertRaisesRegex(RuntimeError, "이미 실행"):
                        with run.pipeline_lock():
                            self.fail("동시 실행이 허용됐습니다.")

                with run.pipeline_lock():
                    pass

    def test_cli_forwards_budgets_and_returns_failure_for_partial_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(run, "LOCK_PATH", Path(temporary) / "pipeline.lock"), \
                 patch.object(run, "check_database_schema"), \
                 patch.object(run, "run_pipeline", return_value={"status": "partial"}) as execute:

                exit_code = run.main([
                    "--max-downloads", "1",
                    "--max-pages", "2",
                    "--max-ocr", "1",
                ])

            self.assertEqual(exit_code, 1)
            execute.assert_called_once_with(
                max_downloads=1,
                max_pages=2,
                max_ocr=1,
                max_attempts=3,
                retry_failed=False,
                upload_images=False,
            )

    def test_cli_default_has_three_pages_without_download_or_ocr_limit(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(run, "LOCK_PATH", Path(temporary) / "pipeline.lock"), \
                 patch.object(run, "check_database_schema"), \
                 patch.object(run, "run_pipeline", return_value={"status": "success"}) as execute:
                self.assertEqual(run.main([]), 0)
        execute.assert_called_once_with(max_downloads=None, max_pages=3, max_ocr=None, max_attempts=3, retry_failed=False, upload_images=False)

    def test_interrupted_json_publish_preserves_previous_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "cached.json"
            path.write_text('{"previous": true}', encoding="utf-8")

            with patch("app.sirens.processing.os.replace", side_effect=OSError):
                with self.assertRaises(OSError):
                    pipeline.save_json(path, {"new": True})

            self.assertEqual(json.loads(path.read_text()), {"previous": True})
            self.assertEqual(list(root.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
