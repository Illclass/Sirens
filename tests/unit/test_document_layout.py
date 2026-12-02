from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf

from app.documents.pdf.extract import extract_page, open_pdf
from app.documents.pdf.moel.press import PRESS_RELEASE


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
    def test_raw_pdf_reader_returns_source_blocks_without_table_inference(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "sample.pdf"
            with pymupdf.open() as document:
                page = document.new_page()
                page.insert_text((30, 45), "Source line")
                document.save(source)
            with open_pdf(source) as opened:
                page = extract_page(opened[0])

        self.assertEqual(page["blocks"][0]["lines"][0]["spans"][0]["text"], "Source line")
        self.assertNotIn("tables", page)
        self.assertNotIn("headings", page)
        self.assertNotIn("elements", page)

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
        page = PRESS_RELEASE.normalize(PRESS_RELEASE.analyze(source["pages"][0]))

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
        page = PRESS_RELEASE.analyze(source["pages"][0])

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
        page = PRESS_RELEASE.normalize(PRESS_RELEASE.analyze(source["pages"][0]))
        elements = page["elements"]

        self.assertEqual(
            [(item["type"], item["text"]) for item in elements[:3]],
            [("paragraph", "보도시점 2026.11.18"),
             ("heading_candidate", "실제 보도자료 제목"),
             ("paragraph", "- 작은 부제입니다")],
        )
        self.assertLess(elements[0]["bbox"][3], elements[1]["bbox"][1])
        self.assertLess(elements[1]["bbox"][3], elements[2]["bbox"][1])
        self.assertEqual(page["source_blocks"], source["pages"][0]["blocks"])
