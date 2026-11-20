import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from app.collectors.moel.law_board import AttachmentIntegrityError
from app.collectors.moel.state import write_json
from scripts.moel.lawmaking import run


class LawmakingRunTests(unittest.TestCase):
    def test_failed_load_reuses_embeddings_and_completed_post_is_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            post = {"post_id": "100", "title": "입법예고", "source_url": "https://example.test/100"}
            record = root / "structured/100.json"
            notice = root / "notices/100.json"
            write_json(record, post)
            write_json(notice, {"attachments": [{"structured_path": "structured/100/200.json"}]})

            with patch.object(run, "database_lock", return_value=nullcontext()), \
                 patch.object(run, "check_notice_database"), \
                 patch.object(run.structure, "process_notice", return_value=notice) as structure, \
                 patch.object(run.chunk, "process_attachment", return_value=(Path("200.json"), False)), \
                 patch.object(run, "embed_chunks") as embed, \
                 patch.object(run.load, "load_article",
                              side_effect=[RuntimeError, {"document_id": 1, "chunk_count": 1}]) as load:
                embed.side_effect = lambda _source, _output, before_request: before_request()
                options = {"root": root, "skip_collection": True, "connection": Mock()}
                first = run.run_pipeline(**options)
                self.assertEqual((first["failed"], first["embedding_attachments"]), (1, 1))
                self.assertEqual(first["documents"][0]["stage"], "load")

                embed.side_effect = None
                second = run.run_pipeline(**options, max_embeddings=0)
                self.assertEqual((second["completed"], second["embedding_attachments"]), (1, 0))

                write_json(record, {**post, "collected_at": "changed"})
                third = run.run_pipeline(**options)
                self.assertEqual((third["skipped"], third["completed"], third["embedding_attachments"]), (1, 0, 0))
                self.assertEqual((structure.call_count, embed.call_count, load.call_count), (2, 2, 2))

    def test_next_collection_repairs_only_failed_attachment_post(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            write_json(root / "structured/100.json", {
                "post_id": "100", "title": "행정예고", "source_url": "https://example.test/100",
            })
            with patch.object(run, "database_lock", return_value=nullcontext()), \
                 patch.object(run, "check_notice_database"), \
                 patch.object(run, "collect", return_value={"failed": 0}) as collect, \
                 patch.object(run.structure, "process_notice", side_effect=AttachmentIntegrityError):
                first = run.run_pipeline(root=root, connection=Mock())
                self.assertTrue(first["documents"][0]["repair_attachment"])
                run.run_pipeline(root=root, connection=Mock())

            self.assertEqual(collect.call_args.kwargs["repair_ids"], {"100"})
            self.assertFalse(collect.call_args.kwargs["verify_completed"])
