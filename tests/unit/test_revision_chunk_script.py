import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.collectors.moel.state import write_json
from scripts.moel.revision.chunk import run_chunk


class RevisionChunkScriptTests(unittest.TestCase):
    def test_reuse_and_failed_replacement_preserve_existing_chunks(self):
        document = {
            "external_id": "100",
            "attachment_file_id": "200",
            "title": "시험 법령",
            "source_format": "pdf",
            "pages": [{"page_number": 1, "elements": [{
                "type": "paragraph",
                "element_id": "p1_e0",
                "text": "제1조(목적) 최초 본문",
            }]}],
        }

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "structured/100/200.json"
            output = root / "chunks/100/200.json"
            write_json(source, document)
            self.assertEqual(run_chunk(root, "100")["processed"], 1)
            before = output.read_bytes()

            with patch("scripts.moel.law_common.chunk_files.write_json",
                       side_effect=AssertionError("같은 결과는 다시 쓰지 않음")):
                self.assertEqual(run_chunk(root)["reused"], 1)

            document["pages"][0]["elements"][0]["text"] = "제1조(목적) 수정 본문"
            write_json(source, document)

            with patch("app.collectors.moel.state.os.replace", side_effect=OSError("저장 실패")):
                self.assertEqual(run_chunk(root)["failed"], 1)

            self.assertEqual(output.read_bytes(), before)
            self.assertEqual(list(output.parent.iterdir()), [output])
            self.assertEqual(run_chunk(root)["processed"], 1)
            self.assertIn("수정 본문", json.loads(output.read_text())["chunks"][0]["content"])
