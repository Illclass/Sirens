import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from scripts.eval import nfr01


class CardReadableTests(unittest.TestCase):
    def test_network_error_means_unreadable(self):
        with patch.object(nfr01.requests, "get", side_effect=requests.Timeout()):
            self.assertFalse(nfr01.card_readable("https://example.com/card.png"))


class PrepareTests(unittest.TestCase):
    def test_review_only_does_not_touch_the_database(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(nfr01, "connect") as connect:
            nfr01.prepare(Path(folder), only="review")

            connect.assert_not_called()
            self.assertTrue((Path(folder) / "06_human_review.csv").exists())

    def test_routing_only_does_not_sample_sirens(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(nfr01, "connect"), \
                patch.object(nfr01, "sample_sirens") as sample, patch.object(nfr01, "prepare_routing", return_value={}):
            nfr01.prepare(Path(folder), only="routing")

            sample.assert_not_called()


OCR_HEADER = ["siren_id", *(f"정답_{name}" for name in nfr01.OCR_FIELDS),
              *(f"판정_{name}" for name in nfr01.ELEMENTS), *(f"예방대책_{mark}" for mark in nfr01.MEASURE_MARKS), "메모"]


def ocr_row(key, **measures):
    return [key, *("값" for _ in nfr01.OCR_FIELDS), *("맞음" for _ in nfr01.ELEMENTS),
            *(measures.get(mark, "") for mark in nfr01.MEASURE_MARKS), ""]


class ScoreOcrTests(unittest.TestCase):
    def score(self, rows):
        with tempfile.TemporaryDirectory() as folder:
            nfr01.write_csv(Path(folder) / "01_ocr_gold.csv", OCR_HEADER, rows)
            nfr01.write_csv(Path(folder) / "01_ocr_predictions.csv", ["siren_id", *nfr01.OCR_FIELDS],
                            [[row[0], *("값" for _ in nfr01.OCR_FIELDS)] for row in rows])
            return nfr01.score_ocr(Path(folder))

    def test_blank_cells_count_as_zero(self):
        result = self.score([ocr_row("a", 있음="3", 틀림=" ", 누락=" ")])

        self.assertEqual(result["fields"]["예방대책"], {"hit": 1, "total": 1, "rate": 1.0})

    def test_row_with_only_missing_counted_is_measured(self):
        result = self.score([ocr_row("a", 있음="2"), ocr_row("b", 누락="1")])

        self.assertEqual(result["fields"]["예방대책"], {"hit": 1, "total": 2, "rate": 0.5})


SEARCH_HEADER = ["siren_id", "종류", "대상", "사고 내용·유사 사고 요약", "정답(Y/N)", "메모"]


class ScoreSearchTests(unittest.TestCase):
    def score(self, rows):
        with tempfile.TemporaryDirectory() as folder:
            nfr01.write_csv(Path(folder) / "05_search_gold.csv", SEARCH_HEADER, rows)
            return nfr01.score_search(Path(folder))

    def test_unjudged_sirens_are_left_out_and_unlinked_sirens_count_as_miss(self):
        result = self.score([
            ["a", "법령", "규칙 제1조", "", "Y", ""],
            ["b", "법령", "규칙 제2조", "", "", ""],  # 아직 채점 전
            ["c", "법령", "", "", "", "연결 조문 없음"],
        ])

        self.assertEqual(result["law_sirens"], 2)
        self.assertEqual(result["law_hit"], {"hit": 1, "total": 2, "rate": 0.5})
        self.assertEqual(result["law_miss"], ["c"])


if __name__ == "__main__":
    unittest.main()
