from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.moel.press import embed
from app.paths import ENV_FILE, PROJECT_ROOT


class MoelEmbedTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.input = self.root / "chunks.json"
        self.output = self.root / "embeddings.json"
        self.document = {"chunks": [
            {"chunk_id": "a", "text": "first"},
            {"chunk_id": "b", "text": "second"},
        ]}
        self.save_input()
        self.enterContext(patch.dict("os.environ", {"OPENAI_API_KEY": "test-only"}))
        self.enterContext(redirect_stdout(StringIO()))
        self.client = self.enterContext(patch.object(embed, "OpenAI"))
        self.create = self.client.return_value.embeddings.create
        self.set_response([1, 0])

    def save_input(self):
        self.input.write_text(json.dumps(self.document), encoding="utf-8")

    def set_response(self, indices):
        self.create.return_value = SimpleNamespace(
            data=[SimpleNamespace(index=i, embedding=[float(i + 1)] * embed.DIMENSIONS)
                  for i in indices],
            usage=SimpleNamespace(total_tokens=2),
        )

    def run_embed(self):
        embed.embed_chunks(self.input, self.output)

    def test_import_does_not_read_environment(self):
        code = (
            "from unittest.mock import patch\n"
            "with patch('dotenv.load_dotenv') as load:\n"
            "    import scripts.moel.press.embed\n"
            "    load.assert_not_called()\n"
        )
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=PROJECT_ROOT,
                                capture_output=True, text=True, timeout=20)

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_environment_is_loaded_from_root_after_changing_directory(self):
        previous = Path.cwd()

        try:
            os.chdir(self.root)

            with patch.object(embed, "load_dotenv") as load:
                self.run_embed()
                load.assert_called_once_with(ENV_FILE)
        finally:
            os.chdir(previous)

    def test_api_failure_retries_with_explicit_environment_path(self):
        response = self.create.return_value
        self.create.side_effect = [RuntimeError("temporary failure"), response]

        with patch.object(embed, "load_dotenv") as load:
            with self.assertRaises(RuntimeError):
                self.run_embed()

            self.assertFalse(self.output.exists())
            self.run_embed()
            before = self.output.read_bytes()
            self.run_embed()

        self.assertEqual(self.output.read_bytes(), before)
        self.assertEqual(self.create.call_count, 2)
        self.assertEqual(load.call_count, 3)
        self.assertTrue(all(call.args == (ENV_FILE,) for call in load.call_args_list))

    def test_metadata_change_reuses_existing_vectors_without_api_or_rewrite(self):
        self.run_embed()
        before = self.output.read_bytes()
        self.document["pdf_url"] = "https://example.com/source.pdf"
        self.document["chunks"][0]["page_numbers"] = [1]
        self.save_input()
        self.create.reset_mock()
        self.run_embed()
        self.create.assert_not_called()
        self.assertEqual(self.output.read_bytes(), before)

    def test_changed_text_id_model_or_dimensions_are_not_reused(self):
        self.run_embed()
        original = self.output.read_bytes()

        for field, value in [("text", "changed"), ("chunk_id", "changed")]:
            with self.subTest(field=field):
                previous = self.document["chunks"][0][field]
                self.document["chunks"][0][field] = value
                self.save_input()
                with self.assertRaises(FileExistsError):
                    self.run_embed()
                self.document["chunks"][0][field] = previous

        self.save_input()

        for field, value in [("model", "other-model"), ("dimensions", 1024)]:
            with self.subTest(field=field):
                saved = json.loads(original)
                saved[field] = value
                self.output.write_text(json.dumps(saved), encoding="utf-8")
                with self.assertRaises(FileExistsError):
                    self.run_embed()

        self.assertEqual(self.create.call_count, 1)

    def test_out_of_order_response_is_matched_by_index(self):
        self.run_embed()
        rows = json.loads(self.output.read_text())["embeddings"]
        self.assertEqual([(r["chunk_id"], r["embedding"][0]) for r in rows],
                         [("a", 1.0), ("b", 2.0)])

    def test_large_document_batches_keep_ids_and_sum_usage(self):
        def response(**kwargs):
            value = 1.0 if kwargs["input"] == ["first"] else 2.0
            return SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[value] * embed.DIMENSIONS)],
                                   usage=SimpleNamespace(total_tokens=2))
        self.create.side_effect = response
        with patch.object(embed, "MAX_BATCH_BYTES", 5):
            self.run_embed()
        saved = json.loads(self.output.read_text())
        self.assertEqual([(r["chunk_id"], r["embedding"][0]) for r in saved["embeddings"]],
                         [("a", 1.0), ("b", 2.0)])
        self.assertEqual(saved["usage"]["total_tokens"], 4)
        self.assertEqual(self.create.call_count, 2)

    def test_failed_later_batch_leaves_no_partial_output(self):
        self.create.side_effect = [
            SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[1.0] * embed.DIMENSIONS)],
                            usage=SimpleNamespace(total_tokens=1)),
            RuntimeError("second batch failed"),
        ]
        with patch.object(embed, "MAX_BATCH_BYTES", 5):
            with self.assertRaises(RuntimeError):
                self.run_embed()
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob("*.tmp")))

    def test_invalid_indices_leave_no_output_and_retry_succeeds(self):
        for indices in [[0, 0], [-1, 0], [0, 2]]:
            with self.subTest(indices=indices):
                self.set_response(indices)
                with self.assertRaisesRegex(ValueError, "인덱스"):
                    self.run_embed()
                self.assertFalse(self.output.exists())

        self.set_response([1, 0])
        self.run_embed()
        self.assertTrue(self.output.exists())

    def test_existing_temporary_file_is_preserved(self):
        stale = self.output.with_suffix(".json.tmp")
        stale.write_bytes(b"another execution")
        self.run_embed()
        self.assertEqual(stale.read_bytes(), b"another execution")
        self.assertEqual(list(self.root.glob("*.tmp")), [stale])

    def test_write_and_replace_failures_clean_up_and_retry_succeeds(self):
        for target in ["json.dump", "os.replace"]:
            with self.subTest(target=target):
                self.output.unlink(missing_ok=True)
                with patch("scripts.moel.press.embed." + target, side_effect=OSError("failure")):
                    with self.assertRaises(OSError):
                        self.run_embed()
                self.assertFalse(self.output.exists())
                self.assertEqual(list(self.root.glob("*.tmp")), [])
                self.run_embed()
                self.assertEqual(json.loads(self.output.read_text())["chunk_count"], 2)
                self.assertEqual(list(self.root.glob("*.tmp")), [])
