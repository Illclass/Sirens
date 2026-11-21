import unittest

from scripts.moel.lawmaking.structure import attachment_roles, notice_fields


class LawmakingStructureTests(unittest.TestCase):
    def test_deadline_keeps_explicit_time_and_ignores_other_dates(self):
        source = {"attachment_file_id": "100", "page_number": 2}
        result = notice_fields([
            ("고용노동부 공고 제2026-530호", {}),
            ("의견이 있는 기관은 2026년 12월 10일\n18:00까지 의견서를 제출", source),
            ("공시 대상은 2027년 4월 30일까지 공시", {}),
        ])

        self.assertEqual(result["notice_number"], "2026-530")
        self.assertEqual(result["opinion_deadline"], "2026-12-10")
        self.assertEqual(result["opinion_deadline_time"], "18:00")
        self.assertEqual(result["opinion_deadline_sources"][0]["page_number"], 2)

    def test_conflicting_deadlines_are_left_unresolved(self):
        result = notice_fields([
            ("의견 제출은 2026년 12월 7일까지", {"attachment_file_id": "100"}),
            ("의견 제출은 2026년 12월 8일까지", {"attachment_file_id": "200"}),
        ])

        self.assertIsNone(result["opinion_deadline"])
        self.assertEqual(len(result["opinion_deadline_sources"]), 2)

    def test_deadline_accepts_dotted_dates(self):
        result = notice_fields([("의견서를 2026. 11. 30.(월) 18:00까지 제출", {"element_id": "p1"})])

        self.assertEqual(result["opinion_deadline"], "2026-11-30")
        self.assertEqual(result["opinion_deadline_time"], "18:00")
        self.assertEqual(result["opinion_deadline_sources"][0]["element_id"], "p1")

    def test_draft_with_embedded_comparison_retains_both_roles(self):
        document = {
            "source_format": "pdf", "attachment_file_id": "100", "attachment_source_url": "source",
            "pages": [{"page_number": 4, "elements": [
                {"element_id": "p4_e0", "type": "paragraph", "text": "신ㆍ구조문대비표"},
            ]}],
        }
        self.assertEqual(attachment_roles("시행규칙 일부개정령안.pdf", document), ["draft", "comparison"])
        self.assertEqual(attachment_roles("전부개정 행정예고안.hwpx", None), ["notice"])
