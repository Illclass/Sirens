import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from PIL import Image

from app.ocr import local, pipeline
from app.ocr.structure import extract_ocr_text


class LocalOCRTests(unittest.TestCase):
    def test_missing_models_fail_before_loading_or_downloading(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(FileNotFoundError, "prepare-models"):
                local._reader(Path(directory))

    def test_local_result_preserves_korean_confidence_coordinates_and_title(self):
        result = {
            "rec_texts": [" 사고 발생 ", "예방대책", " "],
            "rec_scores": [0.98, 0.95, 0.1],
            "rec_polys": [[[1, 2], [5, 2], [5, 8], [1, 8]]] * 3,
        }
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "사이렌.png"
            Image.new("RGB", (992, 1403)).save(image)
            with patch.object(local, "_reader") as reader:
                reader.return_value.predict.return_value = [result]
                raw = local.run_local_ocr(image)
        self.assertEqual(raw["engine"], local.ENGINE)
        self.assertEqual(raw["images"][0]["name"], "사이렌")
        # Non-template content must be held for review rather than sent to GPT.
        self.assertFalse(raw["prepared"]["validation"]["valid"])
        with self.assertRaisesRegex(ValueError, "검수"):
            extract_ocr_text(raw)
        fields = raw["images"][0]["fields"]
        self.assertEqual(fields[0]["inferConfidence"], 0.98)
        self.assertEqual(fields[0]["boundingPoly"]["vertices"][0], {"x": 1.0, "y": 2.0})
        json.dumps(raw, ensure_ascii=False)

    def test_empty_recognition_is_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "empty.png"
            image.touch()
            with patch.object(local, "_reader") as reader:
                reader.return_value.predict.return_value = [
                    {"rec_texts": [], "rec_scores": [], "rec_polys": []}
                ]
                with self.assertRaisesRegex(ValueError, "비어"):
                    local.run_local_ocr(image)

    def test_missing_image_does_not_initialize_model(self):
        with patch.object(local, "_reader") as reader:
            with self.assertRaises(FileNotFoundError):
                local.run_local_ocr("/missing/sirens/image.png")
            reader.assert_not_called()

    def test_pipeline_uses_local_cache_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw_dir = root / "raw_local"
            output_dir = root / "structured"
            image = root / "card.png"
            image.touch()
            # Old CLOVA cache must never replace local inference.
            (root / "raw").mkdir()
            (root / "raw/card.json").write_text('{"engine": "clova"}')
            source = "https://example.test/card.png"
            raw = {"engine": local.ENGINE, "images": []}
            structured = Mock()
            structured.재해유형 = "떨어짐"
            structured.model_dump.return_value = {"제목": "card"}
            with patch.object(pipeline, "open_siren_database"), \
                 patch.object(pipeline, "load_accident_types", return_value={"떨어짐": 1}), \
                 patch.object(pipeline, "is_duplicate", return_value=False), \
                 patch.object(pipeline, "RAW_DIR", raw_dir), \
                 patch.object(pipeline, "OUTPUT_DIR", output_dir), \
                 patch.object(pipeline, "get_downloaded_images", return_value=[
                     {"local_image_path": str(image), "source_image_url": source}
                 ]), \
                 patch.object(pipeline, "run_local_ocr", return_value=raw) as ocr, \
                 patch.object(pipeline, "prepare_local_ocr", side_effect=lambda raw, image: raw), \
                 patch.object(pipeline, "structure_ocr", return_value=structured) as structure:
                pipeline.main()
                saved = json.loads((output_dir / "card.json").read_text())
                self.assertEqual(saved["이미지링크"], source)
                self.assertTrue(saved["id"])
                self.assertEqual(json.loads((raw_dir / "card.json").read_text()), raw)
                # Rerun skips a completed image.
                pipeline.main()
                ocr.assert_called_once_with(image)
                structure.assert_called_once_with(raw, accident_types=["떨어짐"])
                # A missing structured result reuses the local OCR cache.
                (output_dir / "card.json").unlink()
                pipeline.main()
                ocr.assert_called_once()
                self.assertEqual(structure.call_count, 2)


if __name__ == "__main__":
    unittest.main()
