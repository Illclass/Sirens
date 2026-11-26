import struct
import tempfile
import unittest
from pathlib import Path

import pymupdf

from app.documents.hwp_text import section_paragraphs, section_two_column_tables
from scripts.moel.revision.publication import comparison_pairs, pdf_comparison_pairs


class RevisionPublicationTests(unittest.TestCase):
    def test_hwp_text_excludes_embedded_control_payload(self):
        control = b"\x03\x00" + "숨은표식문자".encode("utf-16-le") + b"\x03\x00"
        value = "제1조 ".encode("utf-16-le") + control + "본문\r".encode("utf-16-le")
        record = struct.pack("<I", 67 | len(value) << 20) + value

        self.assertEqual(list(section_paragraphs(record)), ["제1조 본문"])

    def test_hwp_table_keeps_cell_coordinates_and_multiple_paragraphs(self):
        def record(tag, level, data):
            return struct.pack("<I", tag | level << 10 | len(data) << 20) + data

        data = [record(77, 2, struct.pack("<IHH", 0, 2, 2))]

        for col, row, lines in ((0, 0, ["현행"]), (1, 0, ["개정안"]), (0, 1, ["가.", "나."]), (1, 1, ["다."])):
            cell = bytes(8) + struct.pack("<HHHH", col, row, 1, 1) + bytes(18)
            data.append(record(72, 2, cell))
            data.extend(record(67, 3, text.encode("utf-16-le")) for text in lines)

        table, = section_two_column_tables(b"".join(data))
        left, right = table["rows"][1]["cells"]

        self.assertEqual((left["column_index"], left["paragraphs"]), (0, ["가.", "나."]))
        self.assertEqual((right["column_index"], right["paragraphs"]), (1, ["다."]))

    def test_extracts_only_differing_pairs_from_two_column_tables(self):
        def table(*rows):
            return {
                "type": "table",
                "rows": [{"cells": [
                    {"column_index": column, "text": value} for column, value in enumerate(row)
                ]} for row in rows],
            }

        document = {
            "source_format": "hwpx",
            "sections": [{"elements": [
                table(("개정 후", "개정 전"), ("제2조 변경", "제2조 기존"), ("유 지", "유지"), ("한쪽 문구", "")),
                table(("직급", "현행", "개정안", "증감"), ("계", "19", "20", "1")),
            ]}],
        }

        self.assertEqual(list(comparison_pairs(document)), [("제2조 기존", "제2조 변경")])

    def test_pdf_keeps_columns_and_ruled_continuations_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "revision.pdf"
            with pymupdf.open() as pdf:
                for top, bottom, labels in (
                    (120, 760, ("Before start", "After start")),
                    (80, 260, ("Before continued", "After continued")),
                ):
                    page = pdf.new_page()

                    for x in (75, 298, 520):
                        page.draw_line((x, top), (x, bottom))

                    for x, value in zip((90, 310), labels):
                        page.insert_text((x, top + 40), value)

                    page.insert_text((270, 800), "Footer")

                pdf.save(source)

            document = {"pages": [
                {"page_number": 1, "elements": [
                    {"text": "신ㆍ구조문 대비표"},
                    {"text": "현 행\n개 정 안", "bbox": (143, 124, 451, 140)},
                ]},
                {"page_number": 2, "elements": []},
            ]}
            self.assertEqual(
                list(pdf_comparison_pairs(source, document)),
                [("Before start\nBefore continued", "After start\nAfter continued")],
            )
