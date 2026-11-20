import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from app.collectors.moel.state import write_json
from scripts.moel.revision import run


class RevisionRunTests(unittest.TestCase):
    def test_budget_defers_paid_work_and_completed_input_skips_all_stages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            post = {"post_id": "100", "attachments": [{"file_id": "200", "filename": "law.pdf"}]}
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
                 patch.object(run.structure, "process_attachment", return_value=(structured, False)) as structure, \
                 patch.object(run.chunk, "process_document", return_value=(chunked, False)), \
                 patch.object(run.embed, "embed_chunks", side_effect=request), \
                 patch.object(run.load, "load_article", return_value={"document_id": 1, "chunk_count": 1}) as load:
                deferred = run.run_pipeline(root=root, skip_collection=True, max_embeddings=0, connection=connection)
                self.assertEqual((deferred["pending"], deferred["embedding_attachments"]), (1, 0))
                load.assert_not_called()

                completed = run.run_pipeline(root=root, skip_collection=True, max_embeddings=1, connection=connection)
                self.assertEqual((completed["completed"], completed["embedding_attachments"]), (1, 1))
                load.assert_called_once()

                post["collected_at"] = "새 수집 시각"
                write_json(post_path, post)
                structure.reset_mock()
                skipped = run.run_pipeline(root=root, skip_collection=True, connection=connection)
                self.assertEqual(skipped["skipped"], 1)
                structure.assert_not_called()
                self.assertEqual(json.loads((root / "pipeline/state.json").read_text())["100"]["status"], "completed")
