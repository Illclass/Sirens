import unittest
from pathlib import Path

from app.documents.chunkers.revision import MAX_SIZE, chunk_document
from app.documents.hwpx import extract_hwpx


def paragraph(key, text, **style):
    return {"type": "paragraph", "element_id": key, "text": text, **style}


class RevisionChunkerTests(unittest.TestCase):
    def test_pdf_article_boundaries_inside_block_and_across_pages(self):
        title = "시험 법령"
        document = {"pages": [
            {"page_number": 1, "elements": [
                paragraph("p1_e0", title),
                paragraph("p1_e1", "제1조(목적) 목적 본문\n제2조(정의) 정의 본문"),
                paragraph("p1_e2", "법제처          1          국가법령정보센터"),
            ]},
            {"page_number": 2, "elements": [
                paragraph("p2_e0", title),
                paragraph("p2_e1", "제3조(적용 범위)에 따른 사항\n"
                          "제3조의2(예외) 예외 본문\n부   칙 <법률 제1호>\n제1조(시행일) 공포일"),
            ]},
        ]}

        chunks = chunk_document(document, {"title": title})["chunks"]
        articles = [chunk for chunk in chunks if chunk["chunk_type"] == "article"]

        self.assertEqual([c["article"] for c in articles], ["제1조", "제2조", "제3조의2", "제1조"])
        self.assertEqual(articles[1]["page_numbers"], [1, 2])
        self.assertEqual(articles[1]["source_element_ids"], ["p1_e1", "p2_e1"])
        self.assertIn("제3조(적용 범위)에 따른 사항", articles[1]["content"])
        self.assertEqual(articles[-1]["section"], "부   칙 <법률 제1호>")
        self.assertFalse(any("국가법령정보센터" in c["content"] for c in chunks))

    def test_long_table_never_shares_a_chunk_with_adjacent_table_or_body(self):
        def table(key, value):
            return {"type": "table", "element_id": key, "rows": [
                {"row_index": 0, "cells": [{"column_index": 0, "text": value}]},
            ]}

        document = {"pages": [{"page_number": 1, "elements": [
            paragraph("p1_e0", "제1조(목적) 표 참조"),
            table("p1_e1", "가" * 3200),
            table("p1_e2", "다른 표"),
            paragraph("p1_e3", "이어서 기사 본문"),
        ]}]}
        chunks = chunk_document(document)["chunks"]
        tables = [c for c in chunks if c["chunk_type"] == "table"]

        self.assertEqual([c["chunk_type"] for c in chunks], ["article", "table", "table", "table", "table", "article"])
        self.assertEqual([c["source_table_id"] for c in tables], ["p1_e1"] * 3 + ["p1_e2"])
        self.assertEqual(sum(c["content"].count("가") for c in tables), 3200)
        self.assertTrue(all(len(c["text"]) <= MAX_SIZE for c in chunks))
        self.assertTrue(all(c["article"] == "제1조" for c in chunks))

    def test_real_hwpx_subtitles_and_merged_cell_provenance(self):
        path = (Path(__file__).resolve().parents[1] / "fixtures/moel/hwpx"
                / "revision_20260200904_20260201568.hwpx")
        document = extract_hwpx(path)
        result = chunk_document(document)
        chunks = result["chunks"]
        tables = [c for c in chunks if c["chunk_type"] == "table"]
        merged = "노동위원회 사무처와 사무국 공무원 정원표(제24조제3항 본문 관련)"

        self.assertEqual(result, chunk_document(document))
        self.assertEqual(result["chunk_count"], len(chunks))
        self.assertEqual(len({c["source_table_id"] for c in tables}), 10)
        self.assertEqual(sum(c["content"].count(merged) for c in tables), 1)
        self.assertTrue(any(c["section"] == "1. 개정이유 및 주요내용" for c in chunks))
        self.assertTrue(any(c["section"] == "2. 참고사항" for c in chunks))
        self.assertTrue(any(c["section"] and c["section"].replace(" ", "") == "부칙" for c in chunks))
        self.assertTrue(all(c["source_cell_ids"] and c["source_sections"] for c in tables))
        self.assertTrue(all(c["page_start"] is None and c["page_end"] is None for c in chunks))
