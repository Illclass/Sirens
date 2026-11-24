from contextlib import nullcontext, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from app.documents.chunkers.press import chunk_document
from scripts.moel.press import load


class MoelLoadTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory)
        self.data = self.root / "data/moel/press"
        self.enterContext(patch.object(load, "ROOT", self.root))
        self.enterContext(patch.object(load, "DATA_DIR", self.data))
        self.enterContext(patch.object(load, "get_connection", return_value=nullcontext(Mock())))
        self.enterContext(patch.object(load, "is_valid_file", return_value=True))
        self.upload = self.enterContext(patch.object(load, "upload_original", side_effect=lambda p, d, f, h:
            f"moel/press/originals/{d}/{f}/{h}{p.suffix.lower()}"))
        self.enterContext(redirect_stdout(StringIO()))
        self.raw = dict(external_id="101", title="제목", published_date="2026-11-18",
                        source_url="https://example.com/101", body_text="본문", attachments=[
                            dict(external_file_key="201", original_filename="test.pdf", source_url="url")])
        source = self.data / "attachments/101/201.pdf"
        source.parent.mkdir(parents=True)
        source.write_bytes(b"%PDF-fixture")
        self.structured = dict(external_id="101", attachment_file_id="201", source_file=str(source), pages=[
            dict(page_number=1, elements=[dict(type="paragraph", element_id="p1", text="본문1 " * 130)]),
            dict(page_number=2, elements=[dict(type="paragraph", element_id="p2", text="본문2 " * 130)]),
        ])
        self.chunked = chunk_document(self.structured, self.raw)
        self.embedded = dict(model="text-embedding-3-small", dimensions=1536,
                             chunk_count=len(self.chunked["chunks"]), input_file_hash="old-metadata-hash",
                             embeddings=[dict(chunk_id=c["chunk_id"], text=c["text"], embedding=[float(i)] * 1536)
                                         for i,c in enumerate(self.chunked["chunks"], 1)])
        self.raw_path = self.write("raw/101.json", self.raw)
        self.write("structured/101/201.json", self.structured)
        self.write("chunks/101/201.json", self.chunked)
        self.write("embeddings/101/201.json", self.embedded)

    def write(self, path, value):
        path = self.data / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return path

    def prepare(self):
        return load.prepare_attachment(self.raw, self.raw["attachments"][0])

    def test_matches_vectors_by_id_and_preserves_files(self):
        reversed_vectors = deepcopy(self.embedded)
        reversed_vectors["embeddings"].reverse()
        self.write("embeddings/101/201.json", reversed_vectors)
        before = {p: p.read_bytes() for p in self.data.rglob("*") if p.is_file()}
        item = self.prepare()
        self.assertEqual(item["chunks"][0]["embedding"][0], 1.0)
        self.assertEqual(len(item["sha256"]), 64)
        self.assertEqual(item["local_path"], Path(self.structured["source_file"]).resolve())
        self.assertNotIn("storage_key", item)
        self.assertEqual({p: p.read_bytes() for p in before}, before)

    def test_rejects_corrupt_embedding_metadata_before_db(self):
        changes = [("dimensions", 1024), ("model", "other-model"),
                   ("model", "text-embedding-3-large"), ("chunk_count", 999)]

        for field, value in changes:
            embedded = deepcopy(self.embedded)
            embedded[field] = value
            self.write("embeddings/101/201.json", embedded)
            with self.subTest(field=field), patch.object(load, "save_moel_document") as save:
                result = load.run_load("101")
                self.assertEqual(result["failed"], 1)
                save.assert_not_called()

    def test_rejects_id_text_and_vector_corruption(self):
        for field, value in [("chunk_id", "different"), ("text", "changed"), ("embedding", [float("nan")] * 1536)]:
            embedded = deepcopy(self.embedded)
            embedded["embeddings"][0][field] = value
            self.write("embeddings/101/201.json", embedded)
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.prepare()

    def test_rejects_stale_chunks_and_wrong_document(self):
        raw = deepcopy(self.raw)
        raw["title"] = "변경된 제목"
        with self.assertRaisesRegex(ValueError, "현재 원문"):
            load.prepare_attachment(raw, raw["attachments"][0])
        wrong = deepcopy(self.chunked)
        wrong["external_id"] = "999"
        self.write("chunks/101/201.json", wrong)
        with self.assertRaisesRegex(ValueError, "ID"):
            self.prepare()

    def test_missing_embeddings_are_pending_and_retry_recovers(self):
        path = self.data / "embeddings/101/201.json"
        path.unlink()
        with patch.object(load, "save_moel_document", return_value={"chunk_count": 2}) as save:
            result = load.run_load("101")
            self.assertEqual(result["pending"], 1)
            save.assert_not_called()
            self.write("embeddings/101/201.json", self.embedded)
            result = load.run_load("101")
            self.assertEqual(result["completed"], 1)
            save.assert_called_once()

    def test_database_failure_can_be_retried_without_secret_output(self):
        with patch.object(load, "save_moel_document", side_effect=[RuntimeError("secret connection"), {"chunk_count": 2}]):
            first = load.run_load("101")
            self.assertEqual(first["failed"], 1)
            self.assertEqual(first["documents"][0]["error"], "RuntimeError")
            self.assertEqual(load.run_load("101")["completed"], 1)

    def test_uploaded_object_is_reused_after_database_failure(self):
        from app.collectors.moel.storage import upload_original
        from app.storage.s3_client import S3BucketSettings
        from tests.unit.test_siren_images import S3
        client = S3()
        settings = S3BucketSettings("offline-moel", "ap-northeast-2")
        self.upload.side_effect = lambda p, d, f, h: upload_original(p, d, f, h, settings=settings, client=client)
        with patch.object(load, "save_moel_document", side_effect=[RuntimeError("DB failed"), {"chunk_count": 2}]) as save:
            self.assertEqual(load.run_load("101")["failed"], 1)
            self.assertEqual(load.run_load("101")["completed"], 1)
        self.assertEqual(len(client.puts), 1)
        item = save.call_args.args[2][0]
        self.assertNotIn("local_path", item)
        self.assertTrue(item["storage_key"].startswith("moel/press/originals/"))

    def test_upload_failure_blocks_database_and_retry_recovers(self):
        self.upload.side_effect = [RuntimeError("S3 failed"), f"moel/press/originals/101/201/{'a' * 64}.pdf"]
        with patch.object(load, "save_moel_document", return_value={"chunk_count": 2}) as save:
            self.assertEqual(load.run_load("101")["failed"], 1)
            save.assert_not_called()
            self.assertEqual(load.run_load("101")["completed"], 1)

    def test_latest_revision_is_selected_from_collection_state(self):
        revision = self.write("raw/revisions/101/latest.json", self.raw)
        self.write("collection/state.json", {"101": {"raw_json": str(revision.relative_to(self.root))}})
        self.assertEqual(list(load.article_paths("101")), [("101", revision)])

    def test_non_pdf_is_metadata_only(self):
        item = load.prepare_attachment(self.raw, dict(external_file_key="202", original_filename="file.hwp", source_url="url"))
        self.assertNotIn("chunks", item)

    def test_actual_hwp_path_from_collection_state_is_used(self):
        path = self.data / "attachments/101/202.hwp"
        path.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1") + b"fixture")
        self.write("collection/state.json", {"101": {"files": [{
            "external_file_key": "202", "status": "completed", "path": str(path.relative_to(self.root)),
        }]}})
        item = load.prepare_attachment(self.raw, dict(external_file_key="202", original_filename="file.hwpx", source_url="url"))
        self.assertEqual(item["original_filename"], "file.hwpx")
        self.assertEqual(item["local_path"], path.resolve())
        self.assertEqual(len(item["sha256"]), 64)
        self.assertNotIn("chunks", item)

    def test_state_path_outside_attachment_directory_is_rejected(self):
        self.write("collection/state.json", {"101": {"files": [{
            "external_file_key": "202", "status": "completed", "path": "other/202.hwp",
        }]}})
        with self.assertRaisesRegex(ValueError, "경로"):
            load.prepare_attachment(self.raw, dict(external_file_key="202", original_filename="file.hwpx", source_url="url"))
