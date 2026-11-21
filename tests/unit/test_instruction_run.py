import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import httpx
from openai import APIStatusError

from app.collectors.moel.storage import validate_storage_key
from scripts.moel.instruction import load, run


class InstructionRunTests(TestCase):
    def test_load_uses_own_feed_and_preserves_administrative_rule_number(self):
        data = {"post_id": "123", "source_url": "https://example.test/123", "title": "관리 규정",
                "law_type": "훈령", "rule_number": "제3호", "registered_at": "2026-11-01", "attachments": []}
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            record = root / "123.json"
            record.write_text(json.dumps(data), encoding="utf-8")
            with patch.object(load, "load_document") as save:
                load.load_article(root, record, Mock(), pipeline_version="version")
        _, _, article, feed, _ = save.call_args.args
        self.assertEqual(feed["code"], "MOEL_INSTRUCTION")
        self.assertEqual(save.call_args.kwargs["board"], "instruction")
        self.assertEqual(article["document_kind"], "law_instruction")
        self.assertEqual(article["source_category"], "훈령")
        self.assertEqual(article["metadata"]["rule_number"], "제3호")
        self.assertEqual(article["metadata"]["pipeline_version"], "version")
        key = "moel/instruction/originals/123/456/" + "a" * 64 + ".pdf"
        self.assertEqual(validate_storage_key(key, board="instruction"), key)
        with self.assertRaises(ValueError):
            validate_storage_key(key, board="revision")

    def test_pipeline_honors_budget_and_redacts_api_status_failure(self):
        post = {"post_id": "123", "title": "관리 규정", "attachments": [{"filename": "전문.pdf"}]}
        request = httpx.Request("POST", "https://example.test/embeddings")
        failure = APIStatusError("must not appear", response=httpx.Response(429, request=request), body=None)

        def embed(_source, _output, *, before_request):
            before_request()
            raise failure

        with TemporaryDirectory() as directory, patch.multiple(
            run, database_lock=Mock(return_value=nullcontext()), check_database=Mock(),
            read_post=Mock(return_value=(post, b"{}")), completed_versions=Mock(return_value={}),
            attachment_path=Mock(return_value=Path("/tmp/example.pdf")), attachment_format=Mock(return_value=".pdf"),
            embed_chunks=Mock(side_effect=embed), store_originals=Mock(return_value={"456": "key"}),
        ), patch.object(
            run.structure, "process_attachment", return_value=(Path("/tmp/456.json"), False),
        ), patch.object(
            run.chunk, "process_document", return_value=(Path("/tmp/456.json"), False),
        ), patch.object(run.load, "load_article") as save:
            root = Path(directory)
            pending = run.run_pipeline(root=root, post_id="123", skip_collection=True,
                                       max_embeddings=0, connection=Mock())
            self.assertEqual(pending["pending"], 1)
            run.store_originals.assert_not_called()
            result = run.run_pipeline(root=root, post_id="123", skip_collection=True,
                                      max_embeddings=1, connection=Mock())
            run.store_originals.assert_called_once_with(root.resolve(), post, board="instruction")
            save.assert_not_called()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["documents"][0]["stage"], "embedding")
        self.assertEqual(result["documents"][0]["error"], "APIStatusError (HTTP 429)")
