from copy import deepcopy
import unittest

from app.documents.pdf.layout import analyze_layout
from app.documents.pdf.normalize import normalize_document


def line(text, size, y):
    bbox = [20, y, 280, y + size]
    return {
        "text": text,
        "bbox": bbox,
        "spans": [{"text": text, "size": size, "bbox": bbox}],
    }


def document(blocks, tables=None):
    return {
        "source_file": "test.pdf",
        "page_count": 1,
        "pages": [{
            "page_number": 1,
            "width": 300,
            "height": 500,
            "coordinate_system": "pymupdf",
            "blocks": [
                {
                    "block_id": index,
                    "type": "text",
                    "text": "\n".join(item["text"] for item in lines),
                    "bbox": [20, lines[0]["bbox"][1], 280, lines[-1]["bbox"][3]],
                    "lines": lines,
                }
                for index, lines in enumerate(blocks)
            ],
            "tables": tables or [],
            "images": [],
        }],
    }


class DocumentLayoutTests(unittest.TestCase):
    def test_text_without_a_detected_cell_is_preserved_as_paragraph(self):
        table = {
            "table_id": "p1_t0",
            "bbox": [0, 200, 300, 400],
            "status": "unverified",
            "row_count": 1,
            "col_count": 1,
            "header": {"names": []},
            "rows": [{"cells": [{"bbox": None, "text": None}]}],
        }
        source = document([[line("셀에 배정되지 않은 원문", 14, 250)]], [table])
        page = normalize_document(analyze_layout(source))["pages"][0]

        self.assertIn(
            "셀에 배정되지 않은 원문",
            [item.get("text") for item in page["elements"]],
        )

    def test_contact_table_does_not_turn_body_into_heading(self):
        source = document(
            [[line("일반 본문입니다. " * 5, 14, 40)],
             [line("연락처 " * 50, 10, 250)]],
            [{"table_id": "p1_t0", "bbox": [0, 200, 300, 400]}],
        )
        before = deepcopy(source)
        page = analyze_layout(source)["pages"][0]

        self.assertEqual(page["body_font_size"], 14)
        self.assertEqual(page["headings"], [])
        self.assertEqual(source, before)

    def test_mixed_block_keeps_title_metadata_and_subtitle_in_order(self):
        source = document([
            [line("보도시점 2026.11.18", 10, 10),
             line("실제 보도자료 제목", 26, 40),
             line("- 작은 부제입니다", 14, 80)],
            [line("일반 본문입니다. " * 10, 14, 120)],
        ])
        result = normalize_document(analyze_layout(source))
        elements = result["pages"][0]["elements"]

        self.assertEqual(
            [(item["type"], item["text"]) for item in elements[:3]],
            [("paragraph", "보도시점 2026.11.18"),
             ("heading_candidate", "실제 보도자료 제목"),
             ("paragraph", "- 작은 부제입니다")],
        )
        self.assertLess(elements[0]["bbox"][3], elements[1]["bbox"][1])
        self.assertLess(elements[1]["bbox"][3], elements[2]["bbox"][1])
        self.assertEqual(result["pages"][0]["source_blocks"], source["pages"][0]["blocks"])
