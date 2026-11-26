import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

from scripts.moel.lawmaking.load import notice_detail_fields
from scripts.moel.lawmaking.structure import (
    attachment_roles, is_notice_text, notice_descriptions, notice_fields, notice_submissions, pdf_layout_sources,
    repeal_clause,
)


class LawmakingStructureTests(unittest.TestCase):
    def test_reloading_a_legacy_hwp_restores_the_archived_attachment(self):
        content = b"archived hwp"
        original = {
            "file_id": "100", "filename": "100_예고문.hwp", "local_path": "attachments/123/100_예고문.hwp",
            "sha256": hashlib.sha256(content).hexdigest(),
        }
        post = {"post_id": "123", "title": "일부개정 입법예고", "attachments": [original]}
        notice = {"attachments": [{"attachment_file_id": "100", "structured_path": None, "roles": ["notice"]}]}

        def restore_file(source, board, post_id, file_id, digest):
            source.parent.mkdir(parents=True)
            source.write_bytes(content)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            with patch("app.collectors.moel.law_board.restore_attachment", side_effect=restore_file) as restore, \
                    patch("scripts.moel.lawmaking.load.read_hwp_paragraphs", return_value=[
                        "1. 개정 이유", "현장 의견을 반영함.", "2. 주요 내용", "점검 기준을 정비함.",
                    ]):
                fields = notice_detail_fields(root, post, notice)

            restore.assert_called_once_with(root / original["local_path"], "lawmaking", "123", "100", original["sha256"])

        self.assertEqual(fields["purpose"], "현장 의견을 반영함.")
        self.assertEqual(fields["major_changes"], "점검 기준을 정비함.")

    def test_submission_contacts_use_only_explicit_opinion_instructions(self):
        result = notice_submissions([[
            "담당자 이메일: help@example.org", "3. 의견 제출",
            "국민참여입법센터(http:", "//opinion.lawmaking.go.kr)를 통하여 온라인으로 의견을 제출",
            "1) 우편주소: 세종특별자치시 한누리대로 422", "정부세종청사 11동 고용노동부",
            "2) 전자우편(이메일): notice@example.org",
            "4. 기타 사항", "이메일: questions@example.org",
        ]])

        self.assertEqual(result, {
            "opinion_submission_url": "http://opinion.lawmaking.go.kr",
            "opinion_submission_email": "notice@example.org",
            "opinion_submission_address": "세종특별자치시 한누리대로 422 정부세종청사 11동 고용노동부",
        })

    def test_submission_contacts_use_first_email_and_leave_conflicting_addresses_unset(self):
        result = notice_submissions([[
            "의견 제출", "일반우편: (30148) 세종특별자치시 법원로 82",
            "12월 1일 이후에는 (30117) 세종특별자치시 한누리대로 422로 우편 제출",
            "전자우편: b@example.org, a@example.org",
            "홈페이지(https://www.example.org)에서 자세한 사항을 확인",
        ], ["의견 제출", "전자우편: c@example.org"]])

        self.assertEqual(result, {
            "opinion_submission_url": None,
            "opinion_submission_email": "b@example.org",
            "opinion_submission_address": None,
        })

    def test_submission_url_keeps_the_explicit_form_path(self):
        result = notice_submissions([["의견 제출", "온라인 제출: https://example.org/forms/submit?id=10"]])

        self.assertEqual(result["opinion_submission_url"], "https://example.org/forms/submit?id=10")

    def test_descriptions_prefer_separate_sections_and_skip_conflicts(self):
        self.assertEqual(notice_descriptions([
            ["1. 개정 이유", "절차를 정비함.", "2. 주요 내용", "가. 제출 대상을 변경함.", "3. 의견 제출", "전자우편으로 제출"],
            ["1. 개정이유 및 주요내용", "공통 서술", "2. 의견제출"],
        ]), {"purpose": "절차를 정비함.", "major_changes": "가. 제출 대상을 변경함."})
        self.assertIsNone(notice_descriptions([
            ["1. 개정 이유", "근거 A"], ["1. 개정 이유", "근거 B"],
        ])["purpose"])

    def test_descriptions_keep_combined_section_and_exclude_the_following_section(self):
        self.assertEqual(notice_descriptions([
            ["1. 개정 이유 및 주요 내용", "현장 점검 기준을 정비함.", "2. 참고 사항", "별첨 참조"],
        ]), {"purpose": "현장 점검 기준을 정비함.", "major_changes": "현장 점검 기준을 정비함."})

    def test_alternate_reason_heading_is_recognized(self):
        result = notice_descriptions([
            ["1. 추진배경", "현장 의견을 반영함.", "2. 주요 내용", "정기 점검 주기를 조정함."],
        ])

        self.assertEqual(result, {"purpose": "현장 의견을 반영함.", "major_changes": "정기 점검 주기를 조정함."})

    def test_notice_identity_matches_words_split_across_pdf_lines(self):
        self.assertTrue(is_notice_text("◉고용노동부공고 제\n2026-463호\n다음과 같이 공고합니\n다."))

    def test_repeal_clause_uses_complete_operative_sentence(self):
        sentence = "「현장지침」(고용노동부고시 제2012-2호, 2012.1.2.)을 폐지한다."
        self.assertEqual(repeal_clause([["폐지안", sentence, "부칙"]]), sentence)
        self.assertIsNone(repeal_clause([["현장지침 고시를 폐지한"]]))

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

    def test_deadline_accepts_korean_hour_and_minute(self):
        for clock, expected in (("18시", "18:00"), ("18시 30분", "18:30")):
            with self.subTest(clock=clock):
                result = notice_fields([(f"의견서를 2026년 8월 31일 {clock}까지 제출", {})])
                self.assertEqual(result["opinion_deadline"], "2026-08-31")
                self.assertEqual(result["opinion_deadline_time"], expected)

    def test_pdf_deadline_reorders_characters_on_same_line(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "notice.pdf"
            with pymupdf.open() as pdf:
                page = pdf.new_page()

                for x, text in ((20, "의견 제출"), (205, "년"), (250, "월"), (295, "일까지"),
                                (150, "2026"), (230, "9"), (275, "2")):
                    page.insert_text((x, 100), text, fontname="korea", fontsize=11)

                pdf.save(source)

            document = {"attachment_file_id": "100", "attachment_source_url": "source"}
            result = notice_fields(pdf_layout_sources(source, document))
            self.assertEqual(result["opinion_deadline"], "2026-09-02")
            self.assertEqual(result["opinion_deadline_sources"][0]["page_number"], 1)
            self.assertEqual(result["opinion_deadline_sources"][0]["attachment_file_id"], "100")

    def test_draft_with_embedded_comparison_retains_both_roles(self):
        document = {
            "source_format": "pdf", "attachment_file_id": "100", "attachment_source_url": "source",
            "pages": [{"page_number": 4, "elements": [
                {"element_id": "p4_e0", "type": "paragraph", "text": "신ㆍ구조문대비표"},
            ]}],
        }
        self.assertEqual(attachment_roles("시행규칙 일부개정령안.pdf", document), ["draft", "comparison"])
        self.assertEqual(attachment_roles("전부개정 행정예고안.hwpx", None), ["notice"])
