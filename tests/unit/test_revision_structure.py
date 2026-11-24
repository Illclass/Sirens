import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from app.collectors.moel.law_board import file_hash
from app.collectors.moel.state import write_json
from scripts.moel.law_common import structure_attachment
from scripts.moel.revision import structure


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/moel/hwpx"


class RevisionStructureTests(unittest.TestCase):
    def test_hwpx_reuse_and_retry_preserve_collection_record_and_previous_result(self):
        fixture = json.loads((FIXTURES / "sources.json").read_text(encoding="utf-8"))[0]
        post_id = fixture["post_id"]
        file_id = parse_qs(urlsplit(fixture["download_url"]).query)["file_seq"][0]

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            local_path = Path("attachments") / post_id / f"{file_id}_{fixture['filename']}"
            source = root / local_path
            source.parent.mkdir(parents=True)
            shutil.copyfile(FIXTURES / fixture["fixture"], source)
            record = root / "structured" / f"{post_id}.json"
            write_json(record, {
                "post_id": post_id,
                "title": fixture["title"],
                "registered_at": fixture["registered_at"],
                "source_url": fixture["source_url"],
                "attachments": [{
                    "file_id": file_id,
                    "filename": fixture["filename"],
                    "local_path": str(local_path),
                    "source_url": fixture["download_url"],
                    "sha256": file_hash(source),
                }],
            })
            collected = record.read_bytes()
            result = structure.run_structure(root, post_id)
            self.assertEqual(result["processed"], 1)
            output = root / "structured" / post_id / f"{file_id}.json"
            before = output.read_bytes()
            document = json.loads(before)

            self.assertEqual(document["external_id"], post_id)
            self.assertEqual(document["attachment_file_id"], file_id)
            self.assertEqual(document["source_url"], fixture["source_url"])
            self.assertEqual(document["attachment_source_url"], fixture["download_url"])
            self.assertTrue(document["sections"][0]["elements"])

            with patch.object(structure_attachment, "extract_hwpx", side_effect=AssertionError("재추출 금지")):
                self.assertEqual(structure.run_structure(root)["reused"], 1)
                source.write_bytes(b"broken")
                self.assertEqual(structure.run_structure(root)["failed"], 1)
                self.assertEqual(output.read_bytes(), before)

            shutil.copyfile(FIXTURES / fixture["fixture"], source)
            output.write_text("{", encoding="utf-8")
            self.assertEqual(structure.run_structure(root)["processed"], 1)
            self.assertEqual(output.read_bytes(), before)
            self.assertEqual(record.read_bytes(), collected)
