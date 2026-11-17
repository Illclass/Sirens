"""JSON 보존·근거 없는 값 제외·백업 복구 가능성을 확인합니다."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.ocr.records import RecordNormalizer
from scripts.sirens import normalize_json


class JsonNormalizationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.root = self.directory / "sirens"
        (self.root / "structured").mkdir(parents=True)
        (self.root / "downloaded_cards").mkdir()

    def test_keeps_original_values_and_uses_only_matching_evidence(self):
        original = {
            "id": "old-id", "제목": "사고", "이미지링크": "https://portal.kosha.or.kr/image",
            "내용": "원래 내용", "예방대책": ["원래 대책"], "원본이미지": "old/path.png",
            "사고이미지": "old/crop.png", "수집정보": {"post_id": "100"},
        }
        normalizer = RecordNormalizer([
            {**original, "지역": "경기 고양시"},
            {"id": "different-id", "제목": "사고", "기인물": "추측하면 안 되는 값"},
        ], data_dir=self.directory)
        result = normalizer.normalize(original, collected={"post_id": "999", "sha256": "known-hash"})
        normalize_json.assert_preserved(original, result)
        self.assertEqual(result["지역"], "경기 고양시")
        self.assertIsNone(result["기인물"])
        self.assertEqual(result["수집정보"], {"post_id": "100", "sha256": "known-hash"})
        self.assertEqual(normalizer.normalize(result), result)

    def test_unknown_paths_remain_null_and_real_original_path_is_used(self):
        (self.root / "downloaded_cards/사고.png").write_bytes(b"image")
        result = RecordNormalizer(data_dir=self.directory).normalize({"제목": "사고"})
        self.assertEqual(result["원본이미지"], "downloaded_cards/사고.png")
        self.assertIsNone(result["사고이미지"])
        self.assertIsNone(result["게시판링크"])
        self.assertIsNone(result["지역"])
        self.assertEqual(result["수집정보"], {})
        self.assertNotIn("id", result)

    def test_backup_is_byte_identical_and_repeat_changes_nothing(self):
        old = [{"제목": "사고", "id": "fixed", "이미지링크": "https://example.test/card", "예방대책": ["대책"]}]
        baseline = self.root / "all_accidents.json"
        raw = json.dumps(old, ensure_ascii=False).encode()
        baseline.write_bytes(raw)
        (self.root / "structured/card.json").write_text(json.dumps({"제목": "사고"}), encoding="utf-8")
        with patch.object(normalize_json, "DATA_DIR", self.directory):
            result = normalize_json.migrate(apply=True)
            repeat = normalize_json.migrate()
        self.assertEqual((Path(result["backup"]) / "all_accidents.json").read_bytes(), raw)
        self.assertEqual(repeat["changed_files"], 0)
        updated = json.loads(baseline.read_text())
        normalize_json.assert_preserved(old[0], updated[0])
        structured = json.loads((self.root / "structured/card.json").read_text())
        self.assertEqual(structured["id"], "fixed")
        self.assertEqual(structured["이미지링크"], "https://example.test/card")
