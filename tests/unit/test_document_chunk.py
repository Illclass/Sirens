from copy import deepcopy
import unittest
import uuid

from app.documents.chunkers.press import (
    MAX_SIZE, TARGET_SIZE, chunk_document, classify_heading, resolve_table_cells,
)


def element(text, kind="paragraph", name="p1_e0"):
    return {"type": kind, "text": text, "element_id": name}


def document(elements):
    return {
        "external_id": "101",
        "attachment_file_id": "201",
        "source_file": "/attachments/101/201.pdf",
        "pages": [{
            "page_number": 1,
            "page_image_path": "/images/page_1_full.png",
            "elements": elements,
        }],
    }


def merged_table():
    return {
        "type": "table", "element_id": "p1_t0", "source_table_id": "p1_t0",
        "bbox": [0, 0, 200, 60],
        "rows": [
            {"row_index": 0, "cells": [
                {"text": "훈격", "bbox": [0, 0, 100, 20]},
                {"text": "사업장", "bbox": [100, 0, 200, 20]},
            ]},
            {"row_index": 1, "cells": [
                {"text": "장관상", "bbox": [0, 20, 100, 60]},
                {"text": "기업1 " + "가" * 400, "bbox": [100, 20, 200, 40]},
            ]},
            {"row_index": 2, "cells": [
                {"text": None, "bbox": None},
                {"text": "기업2 " + "나" * 400, "bbox": [100, 40, 200, 60]},
            ]},
        ],
    }


class DocumentChunkTests(unittest.TestCase):
    def test_document_title_appears_once_and_inputs_are_preserved(self):
        source = document([
            element("문서 제목", "heading_candidate"),
            element("실제 본문입니다.", name="p1_e1"),
        ])
        metadata = {
            "title": "문서 제목", "published_date": "2026-11-18",
            "attachments": [
                {"external_file_key": "200", "source_url": "https://example.com/200.hwpx"},
                {"external_file_key": "201", "source_url": "https://example.com/201.pdf"},
            ],
        }
        before = deepcopy((source, metadata))
        result = chunk_document(source, metadata)
        chunk = result["chunks"][0]

        self.assertEqual(chunk["text"].count("문서 제목"), 1)
        self.assertEqual(chunk["content"], "실제 본문입니다.")
        self.assertIsNone(chunk["section"])
        self.assertEqual(chunk["date"], "2026-11-18")
        self.assertNotIn("page_image_paths", chunk)
        self.assertEqual(chunk["source_file"], "/attachments/101/201.pdf")
        self.assertEqual(chunk["pdf_url"], "https://example.com/201.pdf")
        self.assertEqual(chunk["page_numbers"], [1])
        self.assertEqual((source, metadata), before)
        self.assertEqual(result, chunk_document(source, metadata))

    def test_pdf_reference_keeps_exact_pages_without_legacy_images(self):
        source = document([element("첫 페이지 내용")])
        source["pages"].append({
            "page_number": 3,
            "page_image_path": "/images/page_3_full.png",
            "elements": [element("셋째 페이지 내용", name="p3_e0")],
        })
        chunk = chunk_document(source)["chunks"][0]

        self.assertEqual(chunk["page_start"], 1)
        self.assertEqual(chunk["page_end"], 3)
        self.assertEqual(chunk["page_numbers"], [1, 3])
        self.assertEqual(chunk["source_file"], source["source_file"])
        self.assertNotIn("page_image_paths", chunk)
        self.assertNotIn("/images/", str(chunk))

    def test_attachment_index_is_not_a_section_or_search_chunk(self):
        index = "붙임 1. 행사 개요\n2. 기관 소개"
        source = document([
            element(index), element("본문입니다.", name="p1_e1"),
        ])
        result = chunk_document(source)

        self.assertEqual(classify_heading(element(index), ""), "attachment_index")
        self.assertEqual(result["chunks"][0]["content"], "본문입니다.")
        self.assertIsNone(result["chunks"][0]["section"])
        self.assertEqual(result["excluded_elements"][0]["role"], "attachment_index")

    def test_paragraph_attachment_title_updates_section(self):
        source = document([
            element("붙임1\n 행사 개요"),
            element("협약식은 오후에 열립니다.", name="p1_e1"),
        ])
        chunk = chunk_document(source)["chunks"][0]

        self.assertEqual(chunk["section"], "붙임1\n 행사 개요")
        self.assertEqual(chunk["content"], "협약식은 오후에 열립니다.")
        self.assertEqual(chunk["section_element_ids"], ["p1_e0"])

    def test_adjacent_attachment_label_and_title_are_combined(self):
        source = document([
            element("붙임2", "heading_candidate"),
            element("기관 소개", "heading_candidate", "p1_e1"),
            element("기관의 설립 연도는 1966년입니다.", name="p1_e2"),
        ])
        chunks = chunk_document(source)["chunks"]

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["section"], "붙임2 기관 소개")
        self.assertEqual(chunks[0]["section_element_ids"], ["p1_e0", "p1_e1"])
        self.assertNotIn("기관 소개", chunks[0]["content"])

    def test_uncertain_headings_and_attachment_references_remain_content(self):
        for text, kind in [
            ("제목인지 확실하지 않습니다.", "heading_candidate"),
            ("모호한 제목 후보", "heading_candidate"),
            ("붙임1에 따라 계획을 추진합니다.", "paragraph"),
            ("붙임 1. 행사 개요\n본문 설명도 함께 들어 있습니다.", "paragraph"),
        ]:
            with self.subTest(text=text):
                item = element(text, kind)
                self.assertEqual(classify_heading(item, ""), "content")
                self.assertEqual(chunk_document(document([item]))["chunks"][0]["content"], text)

    def test_split_table_repeats_header_and_verified_merged_value(self):
        source = document([merged_table()])
        chunks = chunk_document(source)["chunks"]

        self.assertGreaterEqual(len(chunks), 2)

        for chunk in chunks:
            self.assertIn("헤더 후보(미검증)", chunk["content"])
            self.assertIn("열 1: 훈격 | 열 2: 사업장", chunk["content"])

        last = next(chunk for chunk in chunks if "기업2" in chunk["content"])
        self.assertIn("행 3: 열 1: 장관상", last["content"])

    def test_uncertain_new_attachment_does_not_inherit_previous_section(self):
        source = document([
            element("붙임1 행사 개요"),
            element("행사 내용입니다.", name="p1_e1"),
            element("붙임 2 인사말씀 * 실제 발언은 다를 수 있음", name="p1_e2"),
            element("안녕하십니까.", name="p1_e3"),
        ])
        chunks = chunk_document(source)["chunks"]

        self.assertEqual(chunks[0]["section"], "붙임1 행사 개요")
        self.assertIsNone(chunks[-1]["section"])
        self.assertIn("실제 발언은 다를 수 있음", chunks[-1]["content"])

    def test_bare_attachment_label_does_not_consume_uncertain_body(self):
        source = document([
            element("붙임2", "heading_candidate"),
            element("제목으로 확정할 수 없는 본문", name="p1_e1"),
        ])
        result = chunk_document(source)

        self.assertEqual(result["excluded_elements"], [])
        self.assertIn("제목으로 확정할 수 없는 본문", result["chunks"][0]["content"])

    def test_unknown_and_explicitly_empty_cells_are_not_forward_filled(self):
        source = merged_table()
        self.assertEqual(resolve_table_cells(source)[2][0], "장관상")
        source["rows"][2]["cells"][0]["text"] = ""
        self.assertEqual(resolve_table_cells(source)[2][0], "")
        source["rows"][2]["cells"][0]["text"] = None
        source["rows"][1]["cells"][0]["bbox"][3] = 40
        self.assertEqual(resolve_table_cells(source)[2][0], "")

    def test_long_table_row_preserves_document_and_cell_content(self):
        table = {
            "type": "table", "element_id": "p1_t0", "source_table_id": "p1_t0",
            "rows": [{"row_index": 0, "cells": [{"text": "※본문※" * 1000}]}],
        }
        result = chunk_document(document([element("앞선 본문입니다."), table]))
        chunks = result["chunks"]

        self.assertEqual(chunks[0]["content"], "앞선 본문입니다.")
        self.assertTrue(all(len(chunk["text"]) <= MAX_SIZE for chunk in chunks))
        self.assertEqual(sum(chunk["content"].count("※") for chunk in chunks), 2000)
        self.assertTrue(all("행 1: 열 1:" in c["content"] for c in chunks[1:]))

    def test_repeated_long_paragraph_has_unique_stable_uuid_and_order(self):
        source = document([element("반복 문장입니다. " * 600)])
        result = chunk_document(source)
        chunks = result["chunks"]

        self.assertGreater(len(chunks), 1)
        self.assertEqual(len({c["chunk_id"] for c in chunks}), len(chunks))
        self.assertEqual([c["chunk_index"] for c in chunks], list(range(len(chunks))))

        for chunk in chunks:
            uuid.UUID(chunk["chunk_id"])

        self.assertEqual(result, chunk_document(source))
        self.assertEqual(TARGET_SIZE, 800)
