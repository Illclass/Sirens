import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from app.collectors.moel.law_board import verify_attachment
from app.collectors.moel.revision import collect
from app.collectors.moel.state import write_json
from scripts.moel.revision import run
from tests.unit.test_moel_revision import FakeClient


class RevisionRunTests(unittest.TestCase):
    def test_next_run_repairs_only_incomplete_post_with_missing_or_corrupt_attachment(self):
        for damage in ("missing", "corrupt"):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                client = FakeClient(["2", "1"])
                collect(root=root, client=client, baseline_size=2)
                records = {key: json.loads((root / "structured" / f"{key}.json").read_text())
                           for key in ("1", "2")}
                write_json(root / "pipeline/state.json", {
                    "2": {"status": "completed", "version": run.source_version(records["2"])},
                })
                broken = root / records["1"]["attachments"][0]["local_path"]

                if damage == "missing":
                    broken.unlink()
                else:
                    broken.write_bytes(b"corrupt")

                def structure(root, post, attachment):
                    source = root / attachment["local_path"]
                    verify_attachment(source, attachment["sha256"])
                    return root / "structured/1/1.json", False

                with patch.object(run, "database_lock", return_value=nullcontext()), \
                     patch.object(run, "check_database"), \
                     patch.object(run, "completed_versions",
                                  return_value={"2": run.source_version(records["2"])}), \
                     patch.object(run, "collect", side_effect=lambda **kw: collect(client=client, **kw)), \
                     patch.object(run.structure, "process_attachment", side_effect=structure), \
                     patch.object(run.chunk, "process_document", return_value=(root / "chunks/1/1.json", False)), \
                     patch.object(run.embed, "embed_chunks"), \
                     patch.object(run.load, "load_article", return_value={"document_id": 1, "chunk_count": 1}):
                    client.details.clear()
                    first = run.run_pipeline(root=root, connection=Mock())
                    self.assertEqual((first["failed"], first["skipped"]), (1, 1))
                    self.assertTrue(first["documents"][0]["repair_attachment"])
                    self.assertEqual(client.details, ["2", "1"])
                    self.assertEqual(client.downloads, 2)

                    client.details.clear()
                    second = run.run_pipeline(root=root, connection=Mock())
                    self.assertEqual((second["completed"], second["skipped"]), (1, 1))
                    self.assertEqual(client.details, ["2", "1"])
                    self.assertEqual(client.downloads, 3)
                    self.assertEqual(broken.read_bytes(), b"%PDF-1.7 fixture")

    def test_budget_defers_paid_work_and_completed_input_skips_all_stages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            post = {"post_id": "100", "title": "법령", "source_url": "https://example.test/100", "attachments": [
                {"file_id": "200", "filename": "law.pdf", "local_path": "attachments/100/200_law.pdf"},
            ]}
            post_path = root / "structured/100.json"
            write_json(post_path, post)
            structured = root / "structured/100/200.json"
            chunked = root / "chunks/100/200.json"
            connection = Mock()

            def request(input_path, output_path, *, before_request):
                before_request()
                return False, 10

            with patch.object(run, "database_lock", return_value=nullcontext()), \
                 patch.object(run, "check_database"), \
                 patch.object(run, "completed_versions", side_effect=[{}, {}, {"100": run.source_version(post)}]), \
                 patch.object(run, "store_originals", return_value={}) as store, \
                 patch.object(run.structure, "process_attachment", return_value=(structured, False)) as structure, \
                 patch.object(run.chunk, "process_document", return_value=(chunked, False)), \
                 patch.object(run.embed, "embed_chunks", side_effect=request), \
                 patch.object(run.load, "load_article", return_value={"document_id": 1, "chunk_count": 1}) as load:
                deferred = run.run_pipeline(root=root, skip_collection=True, max_embeddings=0, connection=connection)
                self.assertEqual((deferred["pending"], deferred["embedding_attachments"]), (1, 0))
                load.assert_not_called()
                store.assert_not_called()

                completed = run.run_pipeline(root=root, skip_collection=True, max_embeddings=1, connection=connection)
                self.assertEqual((completed["completed"], completed["embedding_attachments"]), (1, 1))
                load.assert_called_once()
                store.assert_called_once()

                post["collected_at"] = "새 수집 시각"
                write_json(post_path, post)
                structure.reset_mock()
                skipped = run.run_pipeline(root=root, skip_collection=True, connection=connection)
                self.assertEqual(skipped["skipped"], 1)
                structure.assert_not_called()
                self.assertEqual(json.loads((root / "pipeline/state.json").read_text())["100"]["status"], "completed")
