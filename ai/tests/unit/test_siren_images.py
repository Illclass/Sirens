"""AWS 설정을 읽지 않는 원본 이미지 업로드·JSON 교체·DB 갱신 테스트."""
import copy
import hashlib
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from PIL import Image

from app.sirens import images
from app.db.sirens.evidence import EvidenceIndex
from app.db.sirens.links import FIELDS, LinkWriter
from app.db.sirens.image_schema import REQUIRED_COLUMNS
from app.db.sirens.transform import transform_siren
from app.ocr.validation import RecordNormalizer
from app.sirens.processing import save_json
from scripts.sirens import run, upload_images


class S3Error(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}


class S3:
    def __init__(self):
        self.objects = {}
        self.puts = []
        self.fail = None

    def head_object(self, **kwargs):
        key = kwargs["Key"]

        if self.fail and self.fail in key:
            raise RuntimeError("credential=DO_NOT_PRINT")

        if key not in self.objects:
            raise S3Error("404")

        return self.objects[key]

    def put_object(self, **kwargs):
        self.puts.append(kwargs)

        if kwargs["Key"] in self.objects:
            raise S3Error("412")

        self.objects[kwargs["Key"]] = {
            "Metadata": kwargs["Metadata"], "ContentLength": len(kwargs["Body"]),
        }


class Database:
    def __init__(self, records):
        self.records = {str(record["id"]): {
            "source": record["이미지링크"], "image_key": None,
            "embedding": [1, 2], "description": "preserve me", "storage_key": None,
            "source_file_key": None, "source_sha256": None,
        } for record in records}
        self.calls = []
        self.fail_attachment = None
        self.fail_chunk = None
        self.before_select = None

    @contextmanager
    def transaction(self):
        snapshot = copy.deepcopy(self.records)
        try:
            yield
        except BaseException:
            self.records = snapshot
            raise

    def execute(self, sql, parameters=()):
        self.calls.append((sql, parameters))
        statement = " ".join(sql.split())

        if statement.startswith("SELECT table_name, column_name FROM information_schema.columns"):
            return Mock(fetchall=Mock(return_value=[
                (table, column) for table, columns in REQUIRED_COLUMNS.items() for column in sorted(columns)
            ]))

        if statement.startswith("SELECT id, source_image_url, image_key"):
            if self.before_select:
                self.before_select()

            record_id = parameters[0]
            row = self.records.get(record_id)
            return Mock(fetchone=Mock(return_value=(record_id, row["source"], row["image_key"]) if row else None))

        if statement.startswith("UPDATE public.sirens SET image_key"):
            self.records[parameters[1]]["image_key"] = parameters[0]
        elif statement.startswith("UPDATE public.document_attachment"):
            if self.fail_attachment == parameters[1]:
                raise RuntimeError("database=DO_NOT_PRINT")

            self.records[parameters[1]]["storage_key"] = parameters[0]
        elif statement.startswith("UPDATE public.document_chunks"):
            if self.fail_chunk == parameters[2]:
                raise RuntimeError("chunk update failed")

            row = self.records[parameters[2]]
            row.update(source_file_key=parameters[0], source_sha256=parameters[1])
        else:
            raise AssertionError(statement)

        return Mock(rowcount=1)


class EvidenceTests(unittest.TestCase):
    def test_post_completion_excludes_only_attachments_ignored_as_non_images(self):
        source = "https://example.test/file?atcflNo=card&atcflSeq=1"

        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            state_path = data_dir / "sirens/collection/state.json"
            state_path.parent.mkdir(parents=True)
            state_path.write_text(json.dumps({
                "posts": {"12": {"attachment_ids": ["card:1", "pdf:1", "missing:1", "failed:1"],
                                 "lookup_complete": False}},
                "images": {
                    "card:1": {"source_image_url": source, "post_ids": ["12"]},
                    "pdf:1": {"status": "ignored", "reason": "non_image_attachment"},
                    "failed:1": {"status": "failed", "reason": "download_interrupted"},
                },
            }))

            evidence = EvidenceIndex(data_dir).resolve({"id": "card", "source_image_url": source})

        self.assertEqual(evidence["documents"][0]["expected_files"], ["card:1", "missing:1", "failed:1"])
        self.assertFalse(evidence["documents"][0]["lookup_complete"])


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        (self.directory / "downloaded_cards").mkdir()
        self.settings = images.S3Settings("offline-sirens", "ap-northeast-2")
        self.client = S3()
        self.store = images.S3ImageStore(self.settings, self.client)
        self.record = self.make_record("카드")
        self.database = Database([self.record])
        self.path = self.directory / "all_accidents.json"
        save_json(self.path, [self.record])

    def make_record(self, title):
        path = self.directory / "downloaded_cards" / f"{title}.png"
        Image.new("RGB", (10, 10), "blue").save(path)
        return {"id": str(uuid4()), "제목": title, "내용": "원문", "예방대책": ["대책"],
                "이미지링크": f"https://example.test/{title}.png",
                "원본이미지": f"downloaded_cards/{title}.png", "사고이미지": "cropped/old.png"}

    def process(self, **kwargs):
        return images.process_images(directory=self.directory, apply=True, store=self.store,
                                     connection=self.database, **kwargs)

    def test_upload_then_json_then_db_preserves_all_other_fields_without_backup(self):
        self.database.before_select = lambda: self.assertTrue(
            json.loads(self.path.read_text())[0]["원본이미지"].startswith("sirens/originals/"))
        result = self.process()
        saved = json.loads(self.path.read_text())[0]
        self.assertEqual((result["uploaded"], result["database_updated"]), (1, 1))
        self.assertNotIn("사고이미지", saved)
        self.assertNotIn("image_key", saved)
        self.assertEqual(saved["이미지링크"], self.record["이미지링크"])
        self.assertEqual(saved["내용"], self.record["내용"])
        self.assertEqual(transform_siren(saved)["image_key"], saved["원본이미지"])
        row = self.database.records[self.record["id"]]
        self.assertEqual(row["image_key"], saved["원본이미지"])
        self.assertEqual(row["storage_key"], saved["원본이미지"])
        self.assertEqual(row["source_file_key"], saved["원본이미지"])
        self.assertEqual(row["source_sha256"], saved["원본이미지"].rsplit("/", 1)[1].split(".")[0])
        self.assertEqual((row["embedding"], row["description"]), ([1, 2], "preserve me"))
        self.assertFalse((self.directory / "image_backups").exists())
        put = self.client.puts[0]
        self.assertEqual(put["IfNoneMatch"], "*")
        self.assertEqual(put["ContentType"], "image/png")
        self.assertNotIn("ACL", put)

    def test_rerun_verifies_remote_object_and_does_not_reupload_even_without_local_image(self):
        self.process()
        (self.directory / self.record["원본이미지"]).unlink()
        result = self.process()
        self.assertEqual((result["reused"], result["database_unchanged"]), (1, 1))
        self.assertEqual(len(self.client.puts), 1)

    def test_legacy_s3_url_is_converted_to_key_without_reupload(self):
        self.process()
        record = json.loads(self.path.read_text())[0]
        key = record["원본이미지"]
        old_url = self.settings.base_url + "/" + key
        record["원본이미지"] = old_url
        self.database.records[record["id"]]["image_key"] = old_url
        save_json(self.path, [record])
        result = self.process()
        self.assertEqual((result["reused"], result["database_updated"]), (1, 1))
        self.assertEqual(json.loads(self.path.read_text())[0]["원본이미지"], key)
        self.assertEqual(self.database.records[record["id"]]["image_key"], key)
        self.assertEqual(len(self.client.puts), 1)

    def test_legacy_cloudfront_url_converts_to_key_and_signed_urls_are_rejected(self):
        key, _ = self.store.upload(self.record, self.directory)
        store = images.S3ImageStore(images.S3Settings(
            "offline-sirens", "ap-northeast-2", public_base_url="https://cdn.test/images"), self.client)
        record = {**self.record, "원본이미지": "https://cdn.test/images/" + key}
        self.assertEqual(store.upload(record, self.directory), (key, False))
        record["원본이미지"] += "?X-Amz-Signature=secret"
        with self.assertRaisesRegex(ValueError, "invalid_legacy_image_url"):
            store.upload(record, self.directory)

    def test_chunk_update_failure_rolls_back_database_and_retry_reuses_s3(self):
        self.database.fail_chunk = self.record["id"]
        result = self.process()
        self.assertEqual(result["failed"], 1)
        row = self.database.records[self.record["id"]]
        self.assertIsNone(row["image_key"])
        self.assertIsNone(row["storage_key"])
        self.assertIsNone(row["source_file_key"])
        self.database.fail_chunk = None
        self.assertEqual(self.process()["failed"], 0)
        self.assertEqual(self.process()["failed"], 0)
        self.assertEqual(len(self.client.puts), 1)

    def test_another_accidents_key_is_rejected_before_s3_request(self):
        key, _ = self.store.upload(self.record, self.directory)
        wrong_record = {**self.record, "id": str(uuid4()), "원본이미지": key}
        with patch.object(self.client, "head_object") as head:
            with self.assertRaisesRegex(ValueError, "identity_mismatch"):
                self.store.upload(wrong_record, self.directory)
        head.assert_not_called()

    def test_presigned_access_url_is_generated_only_on_demand_and_never_saved(self):
        self.process()
        before = self.path.read_bytes()
        key = json.loads(before)[0]["원본이미지"]
        with patch.object(self.client, "generate_presigned_url", create=True,
                          return_value="https://temporary.test/image?X-Amz-Signature=temporary") as sign:
            url = self.store.access_url(key)
        sign.assert_called_once_with("get_object", Params={"Bucket": "offline-sirens", "Key": key}, ExpiresIn=900)
        self.assertIn("X-Amz-Signature", url)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.database.records[self.record["id"]]["image_key"], key)

    def test_cloudfront_access_url_is_built_from_stored_key(self):
        key, _ = self.store.upload(self.record, self.directory)
        store = images.S3ImageStore(images.S3Settings(
            "offline-sirens", "ap-northeast-2", public_base_url="https://cdn.test/images"), self.client)
        self.assertEqual(store.access_url(key), "https://cdn.test/images/" + key)

    def test_dry_run_never_reads_configuration_or_connects_or_modifies_json(self):
        before = self.path.read_bytes()
        with patch.object(images.S3Settings, "from_environment", side_effect=AssertionError("settings")), \
             patch.object(images, "create_s3_client", side_effect=AssertionError("AWS")), \
             patch.object(images, "load_dotenv", side_effect=AssertionError("env")), \
             patch("psycopg.connect", side_effect=AssertionError("DB")):
            result = images.process_images(directory=self.directory)
        self.assertEqual(result["mode"], "preview")
        self.assertEqual(result["failed"], 0)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse((self.directory / "image_backups").exists())

    def test_one_upload_failure_keeps_local_path_skips_db_and_continues(self):
        other = self.make_record("다른카드")
        save_json(self.path, [self.record, other])
        self.database = Database([self.record, other])
        self.client.fail = self.record["id"]
        result = self.process()
        first, second = json.loads(self.path.read_text())
        self.assertEqual((result["failed"], result["uploaded"], result["database_updated"]), (1, 1, 1))
        self.assertEqual(first["원본이미지"], self.record["원본이미지"])
        self.assertTrue(second["원본이미지"].startswith("sirens/originals/"))
        self.assertNotIn("사고이미지", first)
        self.assertIsNone(self.database.records[self.record["id"]]["image_key"])
        self.assertNotIn("DO_NOT_PRINT", json.dumps(result))

    def test_db_failure_rolls_back_urls_and_is_recoverable_without_reupload(self):
        self.database.fail_attachment = self.record["id"]
        result = self.process()
        self.assertEqual(result["failed"], 1)
        row = self.database.records[self.record["id"]]
        self.assertIsNone(row["image_key"])
        self.assertIsNone(row["storage_key"])
        self.assertTrue(json.loads(self.path.read_text())[0]["원본이미지"].startswith("sirens/originals/"))
        self.assertNotIn("DO_NOT_PRINT", json.dumps(result))
        self.database.fail_attachment = None
        self.assertEqual(self.process()["database_updated"], 1)
        self.assertEqual(len(self.client.puts), 1)

    def test_json_write_failure_prevents_db_update_and_preserves_input(self):
        before = self.path.read_bytes()
        def write(path, data):
            if path == self.path:
                raise OSError("disk")

            save_json(path, data)
        with patch.object(images, "save_json", side_effect=write):
            result = self.process()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertTrue(all(sql.lstrip().startswith("SELECT table_name") for sql, _ in self.database.calls))

    def test_invalid_path_and_symlink_cannot_upload_other_files(self):
        outside = self.directory / "outside.png"
        Image.new("RGB", (10, 10)).save(outside)
        link = self.directory / "downloaded_cards/link.png"
        link.symlink_to(outside)

        for value in ("../outside.png", str(outside), "downloaded_cards/link.png"):
            with self.subTest(value=value):
                record = {**self.record, "원본이미지": value}
                with self.assertRaises(ValueError):
                    self.store.upload(record, self.directory)

        self.assertEqual(self.client.puts, [])

    def test_failed_remote_verification_does_not_mark_json_ready_for_insert(self):
        self.process()
        self.client.objects.clear()
        result = self.process()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["ready_files"], [])

    def test_permission_failure_is_not_treated_as_missing_object(self):
        with patch.object(self.client, "head_object", side_effect=S3Error("403")):
            self.assertEqual(self.process()["failed"], 1)
        self.assertEqual(self.client.puts, [])

    def test_existing_object_wrong_hash_is_rejected(self):
        self.store.upload(self.record, self.directory)
        next(iter(self.client.objects.values()))["Metadata"]["sha256"] = "wrong"
        self.assertEqual(self.process()["failed"], 1)
        self.assertTrue(all(sql.lstrip().startswith("SELECT table_name") for sql, _ in self.database.calls))

    def test_concurrent_upload_reuses_verified_object_on_precondition_failure(self):
        contents = (self.directory / self.record["원본이미지"]).read_bytes()
        digest = hashlib.sha256(contents).hexdigest()
        head = {"Metadata": {"sha256": digest}, "ContentLength": len(contents)}
        with patch.object(self.client, "head_object", side_effect=[S3Error("404"), head]), \
             patch.object(self.client, "put_object", side_effect=S3Error("412")):
            url, uploaded = self.store.upload(self.record, self.directory)
        self.assertFalse(uploaded)
        self.assertIn(self.record["id"], url)

    def test_source_mismatch_does_not_update_existing_record(self):
        self.database.records[self.record["id"]]["source"] = "https://other.test"
        self.assertEqual(self.process()["failed"], 1)
        self.assertIsNone(self.database.records[self.record["id"]]["image_key"])

    def test_missing_db_row_does_not_insert_or_embed(self):
        self.database.records.clear()
        result = self.process()
        self.assertEqual(result["database_missing"], 1)
        self.assertTrue(all(sql.lstrip().startswith("SELECT") for sql, _ in self.database.calls))

    def test_individual_json_stores_key_even_when_cloudfront_is_configured(self):
        folder = self.directory / "structured"
        folder.mkdir()
        path = folder / "one.json"
        save_json(path, self.record)
        settings = images.S3Settings("offline-sirens", "ap-northeast-2", public_base_url="https://cdn.example.test/images")
        result = images.process_images(directory=self.directory, paths=[folder], apply=True,
                                       store=images.S3ImageStore(settings, self.client), sync_database=False)
        saved = json.loads(path.read_text())
        self.assertEqual(result["uploaded"], 1)
        self.assertTrue(saved["원본이미지"].startswith("sirens/originals/"))
        self.assertNotIn("사고이미지", saved)

    def test_normalizer_removes_crop_field_and_does_not_copy_it_from_legacy_record(self):
        normalizer = RecordNormalizer(records=[self.record], data_dir=self.directory)
        self.assertNotIn("사고이미지", normalizer.normalize(self.record))
        without_crop = {k: v for k, v in self.record.items() if k != "사고이미지"}
        self.assertNotIn("사고이미지", normalizer.normalize(without_crop))


class PipelineImageTests(unittest.TestCase):
    def setUp(self):
        for name in ("process_pending_law_links", "collect_recent_news", "collect_recent_verdicts"):
            patcher = patch.object(run, name, return_value={"status": "success"})
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_pipeline_orders_ocr_upload_insert_and_gates_missing_image_key(self):
        from app.collectors.kosha.collector import CollectionResult
        events = []
        with patch.object(run, "collect_sirens", return_value=CollectionResult(db_status="read_only_ok")), \
             patch.object(run, "run_ocr", side_effect=lambda **kw: events.append("ocr") or {"failed": 0, "held": 0}), \
             patch.object(run, "process_images", side_effect=lambda **kw: events.append("upload") or {"failed": 1, "ready_files": ["good.json"]}) as upload, \
             patch.object(run, "process_pending_news", side_effect=lambda: events.append("news") or {"status": "success"}), \
             patch.object(run, "run_insert", side_effect=lambda **kw: events.append("insert") or {"failed": 0, "held": 0}) as store:
            result = run.run_pipeline(upload_images=True)
        self.assertEqual(events, ["ocr", "upload", "insert", "news"])
        self.assertEqual(result["status"], "partial")
        self.assertTrue(upload.call_args.kwargs["apply"])
        self.assertFalse(upload.call_args.kwargs["sync_database"])
        self.assertTrue(store.call_args.kwargs["require_image_key"])
        self.assertEqual(store.call_args.kwargs["allowed_files"], {"good.json"})

    def test_legacy_pipeline_does_not_read_s3_settings(self):
        from app.collectors.kosha.collector import CollectionResult
        with patch.object(run, "collect_sirens", return_value=CollectionResult(db_status="read_only_ok")), \
             patch.object(run, "run_ocr", return_value={"failed": 0, "held": 0}), \
             patch.object(run, "run_insert", return_value={"failed": 0, "held": 0}), \
             patch.object(run, "process_pending_news", return_value={"status": "schema_missing"}), \
             patch.object(run, "process_images", side_effect=AssertionError("AWS settings")):
            self.assertEqual(run.run_pipeline()["status"], "success")

    def test_existing_link_updates_image_without_changing_other_fields(self):
        record_id = str(uuid4())
        existing = dict.fromkeys(FIELDS)
        existing.update(id=record_id, content_id=1, source_image_url="https://source.test", image_key=None)
        connection = Mock()
        connection.execute.return_value.fetchall.return_value = [tuple(existing[k] for k in FIELDS)]
        writer = LinkWriter.__new__(LinkWriter)
        writer.connection = connection
        writer.link_record = Mock()
        url = f"sirens/originals/{record_id}/{'a' * 64}.png"
        writer.link_existing({"id": record_id, "source_image_url": "https://source.test", "title": "card", "image_key": url})
        self.assertEqual(connection.execute.call_args.args[1], (url, record_id))
        self.assertEqual(writer.link_record.call_args.args[0]["image_key"], url)

    def test_title_only_duplicate_does_not_replace_another_accidents_image(self):
        record_id = str(uuid4())
        existing = dict.fromkeys(FIELDS)
        existing.update(id=record_id, content_id=1, source_image_url="https://other-source.test")
        connection = Mock()
        connection.execute.return_value.fetchall.return_value = [tuple(existing[k] for k in FIELDS)]
        writer = LinkWriter.__new__(LinkWriter)
        writer.connection = connection
        writer.link_record = Mock()
        with self.assertRaises(ValueError):
            writer.link_existing({"id": str(uuid4()), "source_image_url": "https://source.test",
                                  "title": "same title", "image_key": "https://cdn.test/image.png"})
        self.assertEqual(connection.execute.call_count, 1)
        writer.link_record.assert_not_called()

    def test_local_original_path_is_not_mapped_to_db_image_key(self):
        self.assertIsNone(transform_siren({"id": str(uuid4()), "원본이미지": "downloaded_cards/card.png"})["image_key"])
        with self.assertRaises(ValueError):
            transform_siren({"id": str(uuid4()), "원본이미지": "https://cdn.test/card.png?signature=secret"})

    def test_upload_cli_returns_failure_for_errors_or_missing_db_rows(self):
        for key in ("failed", "database_missing"):
            result = {"failed": 0, "database_missing": 0}
            result[key] = 1
            with patch.object(upload_images, "pipeline_lock"), \
                 patch.object(upload_images, "process_images", return_value=result):
                self.assertEqual(upload_images.main(["--apply"]), 1)

    def test_user_interruption_returns_130_without_traceback(self):
        with patch.object(upload_images, "pipeline_lock"), \
             patch.object(upload_images, "process_images", side_effect=KeyboardInterrupt), \
             patch("builtins.print") as output:
            self.assertEqual(upload_images.main(["--apply"]), 130)
        self.assertIn("중단", output.call_args.args[0])

    def test_upload_cli_defaults_to_preview(self):
        with patch.object(upload_images, "pipeline_lock"), \
             patch.object(upload_images, "process_images", return_value={"failed": 0, "database_missing": 0}) as process:
            self.assertEqual(upload_images.main([]), 0)
        self.assertFalse(process.call_args.kwargs["apply"])


if __name__ == "__main__":
    unittest.main()
