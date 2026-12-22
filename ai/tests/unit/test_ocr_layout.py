from copy import deepcopy
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from PIL import Image
from pydantic import ValidationError

from app.ocr.validation import prepare_document, validated_document
from app.ocr.local import ENGINE, prepare_local_ocr, recognize_date_crops
from app.ocr.structure import SirenData, extract_ocr_text, structure_ocr


def field(text, x, y, scale=1):
    return {"inferText": text, "inferConfidence": 0.99, "boundingPoly": {"vertices": [
        {"x": (x + dx) * scale, "y": (y + dy) * scale}
        for dx, dy in [(-20, -10), (20, -10), (20, 10), (-20, 10)]
    ]}}


def card(body="'24년 2월 29일(목) 09:15경 작업 중 사고", release="배포일시: 2024년 3월 1일 17:00", scale=1):
    entries = [
        ("로고잡음", 500, 1350), ("둘째 대책입니다.", 600, 1250),
        ("대책", 150, 1240), (body, 500, 470), ("예방", 150, 1170),
        ("첫째 대책입니다.", 600, 1180), ("건설업", 450, 320),
        ("떨어짐", 660, 320), (release, 500, 200),
    ]
    return {"engine": ENGINE, "images": [{"name": "test", "inferResult": "SUCCESS",
        "convertedImageInfo": {"width": 992 * scale, "height": 1403 * scale},
        "fields": [field(text, x, y, scale) for text, x, y in entries]}]}


class OCRLayoutTests(unittest.TestCase):
    @staticmethod
    def crop_readings(text, other=None):
        return {"region": "accident", "candidates": [
            {"view": "narrow", "scale": 1, "crop_box": [100, 440, 550, 505], "text": text, "confidence": 0.98},
            {"view": "wide", "scale": 2, "crop_box": [100, 440, 900, 505], "text": other or text, "confidence": 0.97},
        ]}

    def test_includes_last_line_above_the_illustration(self):
        raw = card()
        raw["images"][0]["fields"].extend([
            field("균형을", 500, 576),
            field("잃고 개구부로 떨어짐", 500, 628),
            field("삽화 속 텍스트", 500, 665),
        ])

        body = prepare_document(raw, 992, 1403)["prepared"]["sections"]["body"]

        self.assertTrue(body.endswith("잃고 개구부로 떨어짐"))
        self.assertNotIn("삽화 속 텍스트", body)

    def test_date_crop_recovers_actual_prefix_and_keeps_prose(self):
        raw = card(body="'26년1 10월 21일(수) 10:01경 장소와 사고 내용", release="배포일시: 2026년 10월 22일 17:00")
        raw["date_recovery"] = [self.crop_readings("'26년 10월 21일(수) 10:01경")]
        doc = prepare_document(raw, 992, 1403)["prepared"]
        self.assertTrue(doc["validation"]["valid"])
        self.assertEqual(doc["dates"]["사고날짜"], "2026-10-21")
        self.assertTrue(doc["sections"]["body"].endswith("장소와 사고 내용"))
        self.assertIn("date_crop_prefix", [e["rule"] for e in doc["edits"]])

    def test_conflicting_or_single_view_dates_never_become_success(self):
        raw = card(body="'26년1 10월 21일(수) 10:01경 사고", release="배포일시: 2026년 10월 22일 17:00")
        raw["date_recovery"] = [self.crop_readings("'26년 10월 21일(수) 10:01경", "'26년 10월 20일(화) 10:01경")]
        doc = prepare_document(raw, 992, 1403)["prepared"]
        self.assertFalse(doc["validation"]["valid"])
        self.assertIn("date_recovery_conflict", [e["code"] for e in doc["validation"]["errors"]])
        raw["date_recovery"][0]["candidates"] = raw["date_recovery"][0]["candidates"][:1]
        self.assertFalse(prepare_document(raw, 992, 1403)["prepared"]["validation"]["valid"])

    def test_release_date_can_be_recovered_when_whole_header_is_unreadable(self):
        raw = card(release="판독 불가")
        reading = self.crop_readings("2024년 3월 1일 17:00")
        reading["region"] = "release"
        raw["date_recovery"] = [reading]
        doc = prepare_document(raw, 992, 1403)["prepared"]
        self.assertTrue(doc["validation"]["valid"])
        self.assertEqual(doc["dates"]["배포날짜"], "2024-03-01")

    def test_date_retry_uses_source_pixels_at_two_widths_and_scales(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "unrelated_filename.png"
            Image.new("RGB", (992, 1403), "white").save(path)
            reader = Mock()
            reader.predict.return_value = [{"rec_text": "'26년 10월 21일(수)10:01경", "rec_score": 0.98}]
            with patch("app.ocr.local._date_recognizer", return_value=reader):
                result = recognize_date_crops(path, "accident")
            self.assertEqual(reader.predict.call_count, 4)
            self.assertEqual({r["view"] for r in result["candidates"]}, {"narrow", "wide"})
            self.assertEqual({r["scale"] for r in result["candidates"]}, {1, 2})
            self.assertEqual(reader.predict.call_args.args[0].shape[2], 3)

    def test_pipeline_preparation_retries_invalid_date_then_reuses_evidence(self):
        raw = card(body="'26년1 10월 21일(수) 10:01경 사고", release="배포일시: 2026년 10월 22일 17:00")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "not_a_date.png"
            Image.new("RGB", (992, 1403)).save(path)
            with patch("app.ocr.local.recognize_date_crops", return_value=self.crop_readings("'26년 10월 21일(수)10:01경")) as retry:
                fixed = prepare_local_ocr(raw, path, recover_text=False)
                self.assertTrue(fixed["prepared"]["validation"]["valid"])
                repeated = prepare_local_ocr(fixed, path, recover_text=False)
                retry.assert_called_once_with(path, "accident")
                self.assertEqual(repeated["prepared"]["dates"], fixed["prepared"]["dates"])

    def test_line_crop_fixes_typos_when_supported_by_two_scales(self):
        raw = card()
        raw["images"][0]["fields"].append(field("1위에 단어", 400, 530))
        raw["line_recovery"] = [{"region": "body", "row": 1, "crop_box": [100, 500, 900, 555], "original_confidence": 0.95,
            "candidates": [{"scale": scale, "text": "위에 단어", "confidence": 0.99} for scale in (1, 2)]}]
        doc = prepare_document(raw, 992, 1403)["prepared"]
        self.assertIn("위에 단어", doc["text"])
        self.assertNotIn("1위에 단어", doc["text"])
        self.assertIn("line_crop_consensus", [e["rule"] for e in doc["edits"]])
        raw["line_recovery"][0]["candidates"][1]["text"] = "다른 단어"
        self.assertIn("1위에 단어", prepare_document(raw, 992, 1403)["prepared"]["text"])

    def test_required_date_fields_do_not_accept_null(self):
        values = dict(제목=None, 업종=None, 재해유형=None, 사고날짜="2026-10-21", 사고시간="10:01", 배포날짜="2026-10-22", 배포시간="17:00", 내용="사고", 예방대책=[])

        for key in ("사고날짜", "사고시간", "배포날짜", "배포시간"):
            with self.subTest(field=key), self.assertRaises(ValidationError):
                SirenData(**{**values, key: None})

    def test_line_reread_does_not_drop_an_existing_sentence_ending(self):
        raw = card()
        raw["line_recovery"] = [{"region": "prevention", "row": 0,
            "crop_box": [250, 1150, 900, 1200], "original_confidence": 0.95,
            "candidates": [{"scale": scale, "text": "첫째 대책입니다", "confidence": 0.99} for scale in (1, 2)]}]
        doc = prepare_document(raw, 992, 1403)["prepared"]
        self.assertEqual(doc["sections"]["prevention"].splitlines()[0], "첫째 대책입니다.")

    def test_optional_prose_retry_failure_keeps_valid_dates_and_records_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "card.png"
            Image.new("RGB", (992, 1403)).save(path)
            with patch("app.ocr.local.recognize_text_lines", side_effect=RuntimeError("recognition unavailable")):
                raw = prepare_local_ocr(card(), path)
            self.assertTrue(raw["prepared"]["validation"]["valid"])
            self.assertEqual(raw["prepared"]["warnings"][0]["code"], "line_recovery_failed")

    def test_regions_sort_boxes_and_exclude_side_labels_and_logo_without_mutating_raw(self):
        raw = card()
        before = deepcopy(raw)
        doc = prepare_document(raw, 992, 1403)["prepared"]
        self.assertEqual(raw, before)
        self.assertEqual(doc["sections"]["prevention"], "첫째 대책입니다.\n둘째 대책입니다.")
        self.assertNotIn("로고잡음", doc["text"])
        self.assertNotIn("\n예방\n", doc["text"])
        self.assertEqual(doc["dates"], {"배포날짜": "2024-03-01", "배포시간": "17:00", "사고날짜": "2024-02-29", "사고시간": "09:15"})
        self.assertTrue(doc["validation"]["valid"])

    def test_same_line_fragments_sort_left_to_right_and_scaled_coordinates_work(self):
        raw = card(scale=2)
        raw["images"][0]["fields"] += [field("오른쪽", 700, 530, 2), field("왼쪽", 300, 532, 2)]
        doc = prepare_document(raw, 1984, 2806)["prepared"]
        self.assertTrue(doc["sections"]["body"].endswith("왼쪽 오른쪽"))
        self.assertTrue(doc["validation"]["valid"])

    def test_calendar_time_syntax_and_chronology_fail_closed(self):
        cases = [
            ("'23년 2월 29일(수) 09:15경 사고", "accident_datetime_value"),
            ("'24년 2월 29일(목) 24:15경 사고", "accident_datetime_value"),
            ("'24년1 2월 29일(목) 09:15경 사고", "accident_datetime_syntax"),
            ("'24년 2월 29일(목] 09:15경 사고", "accident_datetime_syntax"),
            ("'24년 3월 2일(토) 09:15경 사고", "accident_after_release"),
            ("'24년 3월 1일(금) 17:01경 사고", "accident_after_release"),
        ]

        for body, code in cases:
            with self.subTest(body=body):
                doc = prepare_document(card(body=body), 992, 1403)["prepared"]
                self.assertFalse(doc["validation"]["valid"])
                self.assertIn(code, [e["code"] for e in doc["validation"]["errors"]])
                self.assertEqual(doc["sections"]["body"], body)

    def test_source_weekday_mismatch_warns_without_blocking_or_rewriting(self):
        raw = card(body="'26년 7월 14일(월) 14:25경 사고", release="배포일시: 2026년 7월 15일 17:00")
        doc = validated_document(raw)
        self.assertTrue(doc["validation"]["valid"])
        self.assertEqual(doc["dates"]["사고날짜"], "2026-07-14")
        self.assertEqual(doc["warnings"][0]["source_weekday"], "월")
        self.assertEqual(doc["warnings"][0]["calendar_weekday"], "화")
        self.assertIn("14일(월)", extract_ocr_text(raw))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "card.png"
            Image.new("RGB", (992, 1403)).save(path)
            with patch("app.ocr.local.recognize_date_crops") as retry:
                prepared = prepare_local_ocr(raw, path, recover_text=False)
                retry.assert_not_called()
            self.assertTrue(prepared["prepared"]["validation"]["valid"])

    def test_invalid_release_or_missing_region_is_not_accepted(self):
        for release in ["배포일시: 2024년 13월 1일 17:00", "배포일시: 2024년 3월 1일 17:99", "2024년 3월 1일 17:00"]:
            with self.subTest(release=release):
                self.assertFalse(prepare_document(card(release=release), 992, 1403)["prepared"]["validation"]["valid"])

        raw = card()
        raw["images"][0]["fields"] = [f for f in raw["images"][0]["fields"] if f["inferText"] != "떨어짐"]
        self.assertIn("missing_region", [e["code"] for e in prepare_document(raw, 992, 1403)["prepared"]["validation"]["errors"]])

    def test_cleanup_logs_border_and_duplicate_colon_but_does_not_guess_words(self):
        raw = card(release="배포일시: :2024년 3월 1일 17:00")
        raw["images"][0]["fields"] += [field("| 단어", 400, 530), field("1위에 디발이 A|B", 400, 580)]
        doc = prepare_document(raw, 992, 1403)["prepared"]
        self.assertNotIn("| 단어", doc["text"])
        self.assertIn("1위에 디발이 A|B", doc["text"])
        self.assertEqual(len(doc["edits"]), 2)
        self.assertEqual(doc["sections"]["release"], "배포일시:2024년 3월 1일 17:00")

    def test_invalid_cached_validation_is_recomputed_before_any_gpt_client(self):
        raw = card(body="'24년1 2월 29일(목) 09:15경 사고")
        raw["prepared"] = {"validation": {"valid": True}, "text": "cached"}
        with patch("app.ocr.structure.OpenAI") as client:
            with self.assertRaisesRegex(ValueError, "검수"):
                structure_ocr(raw, accident_types=["떨어짐"])
            client.assert_not_called()

    def test_structured_dates_must_equal_validated_ocr_dates(self):
        raw = card()
        parsed = SirenData(제목=None, 업종="건설업", 재해유형="떨어짐", 사고날짜="2024-02-29", 사고시간="09:15", 배포날짜="2024-03-01", 배포시간="17:00", 내용="사고", 예방대책=["대책"])
        client = Mock()
        client.chat.completions.parse.return_value = Mock(choices=[Mock(message=Mock(parsed=parsed))])
        with patch.dict("os.environ", {"OPENAI_API_KEY": "dummy"}), patch("app.ocr.structure.OpenAI", return_value=client):
            self.assertEqual(structure_ocr(raw, accident_types=["떨어짐"]).제목, "test")
            parsed.사고시간 = "10:15"
            with self.assertRaisesRegex(ValueError, "사고시간"):
                structure_ocr(raw, accident_types=["떨어짐"])

    def test_description_time_must_match_structured_time(self):
        raw = card()
        parsed = SirenData(제목=None, 업종="건설업", 재해유형="떨어짐", 사고날짜="2024-02-29", 사고시간="09:15", 배포날짜="2024-03-01",
                           배포시간="17:00", 내용="'24년 2월 29일(목) 9:15경 사고", 예방대책=["대책"])
        client = Mock()
        client.chat.completions.parse.return_value = Mock(choices=[Mock(message=Mock(parsed=parsed))])
        with patch.dict("os.environ", {"OPENAI_API_KEY": "dummy"}), patch("app.ocr.structure.OpenAI", return_value=client):
            self.assertEqual(structure_ocr(raw, accident_types=["떨어짐"]).사고시간, "09:15")
            # 다른 사고 문장이 섞이면(내용 14:10, 카드 09:15) 저장하지 않습니다.
            parsed.내용 = "'24년 2월 29일(목) 14:10경 다른 현장 사고"
            with self.assertRaisesRegex(ValueError, "사고 시각"):
                structure_ocr(raw, accident_types=["떨어짐"])

    def test_unsupported_layout_and_missing_dimensions_are_held(self):
        raw = card()
        self.assertFalse(prepare_document(raw, 1403, 992)["prepared"]["validation"]["valid"])
        del raw["images"][0]["convertedImageInfo"]
        with self.assertRaises(ValueError):
            extract_ocr_text(raw)
        with self.assertRaises(ValueError):
            validated_document({"engine": ENGINE, "images": []})


if __name__ == "__main__":
    unittest.main()
