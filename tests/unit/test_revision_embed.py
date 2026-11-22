import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.collectors.moel.state import write_json
from scripts.moel.law_common import embed_chunks
from scripts.moel.lawmaking import embed as lawmaking_embed
from scripts.moel.revision import embed


def response(index=0):
    return SimpleNamespace(
        data=[SimpleNamespace(index=index, embedding=[0.1] * embed.DIMENSIONS)],
        usage=SimpleNamespace(total_tokens=7),
    )


class RevisionEmbedTests(unittest.TestCase):
    def test_interrupted_batch_resumes_and_completed_output_is_reused(self):
        self.check_resume(embed, "revision-v1")

    def test_lawmaking_resumes_and_reuses_with_the_same_model(self):
        self.check_resume(lawmaking_embed, "lawmaking-v1")

    def check_resume(self, script, version):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "chunks/100/200.json"
            output = root / "embeddings/100/200.json"
            checkpoint = output.with_suffix(".partial")
            write_json(input_path, {
                "external_id": "100", "attachment_file_id": "200",
                "chunk_version": version, "input_hash": "source-hash",
                "chunk_count": 2, "chunks": [
                    {"chunk_id": "1", "text": "첫 청크"}, {"chunk_id": "2", "text": "다음 청크"},
                ],
            })

            with patch.object(embed_chunks, "MAX_BATCH_INPUTS", 1), patch.object(embed_chunks, "OpenAI") as client:
                create = client.return_value.__enter__.return_value.embeddings.create
                create.side_effect = [response(), response(index=2), response()]

                self.assertEqual(script.run_embed(root)["failed"], 1)
                self.assertFalse(output.exists())
                self.assertEqual(json.loads(checkpoint.read_text())["chunk_count"], 1)

                self.assertEqual(script.run_embed(root, "100")["total_tokens"], 7)
                self.assertEqual([call.kwargs["input"] for call in create.call_args_list],
                                 [["첫 청크"], ["다음 청크"], ["다음 청크"]])
                self.assertFalse(checkpoint.exists())

                saved = json.loads(output.read_text())
                self.assertEqual((saved["model"], saved["dimensions"]), (embed.MODEL, embed.DIMENSIONS))
                self.assertEqual(saved["usage"]["total_tokens"], 14)
                self.assertEqual([row["chunk_id"] for row in saved["embeddings"]], ["1", "2"])

                client.reset_mock()
                self.assertEqual(script.run_embed(root)["reused"], 1)
                client.assert_not_called()
