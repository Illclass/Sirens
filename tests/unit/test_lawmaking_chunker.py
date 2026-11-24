import unittest

from app.documents.chunkers.lawmaking import chunk_document
from app.documents.chunkers.legal import MAX_SIZE


def paragraph(key, text):
    return {"element_id": key, "type": "paragraph", "text": text}


class LawmakingChunkerTests(unittest.TestCase):
    def setUp(self):
        self.notice = {
            "post_id": "10", "notice_kind": "입법", "title": "시행규칙 일부개정령안 입법예고",
            "source_url": "https://example.test/10", "notice_number": "2026-10",
        }
        self.attachment = {"attachment_file_id": "20", "source_url": "https://example.test/20"}
        self.document = {
            "external_id": "10", "attachment_file_id": "20", "source_url": self.notice["source_url"],
            "attachment_source_url": self.attachment["source_url"], "source_file": "/tmp/source",
            "source_sha256": "test-hash",
        }

    def chunk(self, source_format, locations, roles):
        units = "pages" if source_format == "pdf" else "sections"
        self.document.update(source_format=source_format, **{units: locations})
        self.attachment["roles"] = roles

        return chunk_document(self.document, self.notice, self.attachment)["chunks"]

    def test_deadline_has_notice_evidence_and_stays_with_submission_method(self):
        source = "Contents/section0.xml"
        self.notice.update(opinion_deadline="2026-12-07", opinion_deadline_sources=[{
            "attachment_file_id": "20", "element_id": "p4", "date": "2026-12-07", "source_section": source,
        }])
        chunks = self.chunk("hwpx", [{"source_section": source, "elements": [
            paragraph("p1", "1. 주요 내용"),
            paragraph("p2", "이 규정은 2026년 12월 8일부터 시행한다."),
            paragraph("p3", "2. 의견제출"),
            paragraph("p4", "의견을 2026년 12월 7일까지 제출해 주세요."),
            paragraph("p5", "제출처는 담당 부서입니다."),
        ]}], ["notice"])

        self.assertEqual([None, "2026-12-07"], [chunk["opinion_deadline"] for chunk in chunks])
        self.assertIn("제출처", chunks[1]["content"])
        self.assertEqual([source], chunks[1]["source_sections"])
        self.assertEqual(["p3", "p4", "p5"], chunks[1]["source_element_ids"])

    def test_pdf_draft_article_and_form_stop_before_unpaired_comparison(self):
        chunks = self.chunk("pdf", [
            {"page_number": 2, "elements": [
                paragraph("p2e0", "제109조제1항제1호중“연구”를"),
                paragraph("p2e1", "“연구 또는 수출”로 한다."),
                paragraph("p2e2", "별지제43호서식제2호중“연구”를 변경한다."),
            ]},
            {"page_number": 3, "elements": [
                paragraph("p3e0", "신ㆍ구조문대비표"),
                paragraph("p3e1", "제109조(현행 문구)"),
                paragraph("p3e2", "제109조(개정 문구)"),
            ]},
            {"page_number": 4, "elements": [paragraph("p4e0", "비교 문구 계속")]},
        ], ["draft", "comparison"])

        self.assertEqual("제109조", chunks[0]["article"])
        self.assertEqual(["p2e0", "p2e1"], chunks[0]["source_element_ids"])
        self.assertEqual("별지제43호서식", chunks[1]["section"])
        self.assertIsNone(chunks[1]["article"])
        self.assertEqual(["unpaired", "unpaired"], [chunk["comparison_status"] for chunk in chunks[2:]])
        self.assertEqual([[3], [4]], [chunk["page_numbers"] for chunk in chunks[2:]])

    def test_hwpx_comparison_requires_two_distinct_single_cells(self):
        rows = []

        for index, values in enumerate([
            ("현 행", "개 정 안"), ("제1조(목적) 현행", "제2조(목적) 개정"),
            ("긴 내용 " * MAX_SIZE, "개정"), ("병합", ""),
        ]):
            cells = [{"cell_id": f"r{index}c{column}", "column_index": column, "text": value}
                     for column, value in enumerate(values)]
            rows.append({"row_index": index, "cells": cells})

        rows[3]["cells"][0]["col_span"] = 2
        rows[3]["cells"][1]["covered_by"] = "r3c0"
        table = {"element_id": "table", "type": "table", "rows": rows}
        chunks = self.chunk("hwpx", [{"source_section": "section", "elements": [table]}], ["comparison"])

        first, *rest = chunks
        self.assertEqual("paired", first["comparison_status"])
        self.assertEqual(["r1c0", "r1c1"], first["source_cell_ids"])
        self.assertEqual(("제1조", "제2조"), (first["before_article"], first["after_article"]))
        self.assertTrue(all(chunk["comparison_status"] == "unpaired" for chunk in rest))
        self.assertEqual(["r3c0"], rest[-1]["source_cell_ids"])
        self.assertTrue(all(len(chunk["text"]) <= MAX_SIZE for chunk in chunks))

    def test_pdf_table_does_not_infer_pairs_from_detected_columns(self):
        table = {
            "element_id": "p3e0", "type": "table",
            "rows": [
                {"row_index": 0, "cells": [
                    {"column_index": 0, "text": "현행"}, {"column_index": 1, "text": "개정안"},
                ]},
                {"row_index": 1, "cells": [
                    {"column_index": 0, "text": "기존 문구"}, {"column_index": 1, "text": "새 문구"},
                ]},
            ],
        }
        chunks = self.chunk("pdf", [{"page_number": 3, "elements": [table]}], ["comparison"])

        self.assertTrue(all(chunk["comparison_status"] == "unpaired" for chunk in chunks))
        self.assertEqual(["열 1: 기존 문구", "열 2: 새 문구"],
                         [chunk["content"] for chunk in chunks if chunk["source_row_index"] == 1])
        self.assertTrue(all(chunk["source_element_ids"] == ["p3e0"] for chunk in chunks))
