from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.moel import structure


class MoelStructureTests(unittest.TestCase):
    def test_new_document_saves_json_without_extracting_images(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            pdf = root / "attachments/101/201.pdf"
            pdf.parent.mkdir(parents=True)
            pdf.write_bytes(b"%PDF-fixture")
            normalized = {
                "source_file": str(pdf), "page_count": 1,
                "pages": [{
                    "page_number": 1,
                    "elements": [{"type": "image", "source_image_id": 1}],
                }],
            }

            with patch.object(structure, "DATA_DIR", root), \
                 patch.object(structure, "ATTACHMENTS_DIR", root / "attachments"), \
                 patch.object(structure, "extract_pdf", return_value={}), \
                 patch.object(structure, "analyze_layout", return_value={}), \
                 patch.object(structure, "normalize_document", return_value=deepcopy(normalized)), \
                 patch("pymupdf.open", side_effect=AssertionError("이미지 추출·렌더링 금지")):
                result = structure.process_pdf(pdf)

            saved = json.loads(result.read_text())
            self.assertEqual(saved["source_file"], str(pdf))
            self.assertEqual(saved["external_id"], "101")
            self.assertEqual(saved["attachment_file_id"], "201")
            self.assertNotIn("page_image_path", saved["pages"][0])
            self.assertFalse((root / "images").exists())

    def test_existing_document_is_reused_without_rendering_or_rewriting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            pdf = root / "attachments/101/201.pdf"
            pdf.parent.mkdir(parents=True)
            pdf.write_bytes(b"%PDF-fixture")
            saved = root / "structured/101/201.json"
            saved.parent.mkdir(parents=True)
            saved.write_text('{"pages": [{"page_number": 1, "page_image_path": "legacy.png"}]}')
            before = saved.read_bytes()

            with patch.object(structure, "DATA_DIR", root), \
                 patch.object(structure, "ATTACHMENTS_DIR", root / "attachments"), \
                 patch.object(structure, "extract_pdf", side_effect=AssertionError("재추출 금지")):
                self.assertEqual(structure.process_pdf(pdf), saved)

            self.assertEqual(saved.read_bytes(), before)
            self.assertFalse((root / "images").exists())
