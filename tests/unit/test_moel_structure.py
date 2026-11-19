from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.moel.press import structure


class MoelStructureTests(unittest.TestCase):
    def test_changed_pdf_rebuilds_cache_then_reuses_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            pdf = root / "attachments/101/201.pdf"
            pdf.parent.mkdir(parents=True)
            pdf.write_bytes(b"%PDF-first")
            normalized = {"source_file": str(pdf), "page_count": 1,
                          "pages": [{"page_number": 1, "elements": []}]}
            with patch.object(structure, "DATA_DIR", root), \
                 patch.object(structure, "ATTACHMENTS_DIR", root / "attachments"), \
                 patch.object(structure, "extract_pdf", return_value={}) as extract, \
                 patch.object(structure, "analyze_layout", return_value={}), \
                 patch.object(structure, "normalize_document", side_effect=lambda _: deepcopy(normalized)):
                output = structure.process_pdf(pdf)
                pdf.write_bytes(b"%PDF-changed")
                structure.process_pdf(pdf)
                self.assertEqual(extract.call_count, 2)
                self.assertEqual(json.loads(output.read_text())["source_sha256"],
                                 hashlib.sha256(pdf.read_bytes()).hexdigest())
                before = output.read_bytes()
                structure.process_pdf(pdf)
                self.assertEqual(extract.call_count, 2)
                self.assertEqual(output.read_bytes(), before)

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
            saved.write_text(json.dumps({
                "source_file": str(pdf), "source_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
                "external_id": "101", "attachment_file_id": "201",
                "pages": [{"page_number": 1, "page_image_path": "legacy.png"}],
            }))
            before = saved.read_bytes()

            with patch.object(structure, "DATA_DIR", root), \
                 patch.object(structure, "ATTACHMENTS_DIR", root / "attachments"), \
                 patch.object(structure, "extract_pdf", side_effect=AssertionError("재추출 금지")):
                self.assertEqual(structure.process_pdf(pdf), saved)

            self.assertEqual(saved.read_bytes(), before)
            self.assertFalse((root / "images").exists())
