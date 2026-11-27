import struct
import tempfile
import unittest
from datetime import date
from pathlib import Path

import pymupdf

from app.documents.hwp_text import section_paragraphs, section_two_column_tables
from scripts.moel.revision.publication import (
    annex_comparison_pairs, comparison_pairs, pdf_comparison_pairs, publication_details,
)
from scripts.moel.revision.summary import version_excerpt


class RevisionPublicationTests(unittest.TestCase):
    def test_summary_fallback_keeps_comparison_columns_empty(self):
        post = {"title": "업무 시행규칙 일부개정령", "attachments": []}
        body = (
            "붙임과 같이 개정하였음을 알려드립니다.\n"
            "공포번호: 고용노동부령 제405호\n공포일: 2023. 12. 29.\n[시행 2024. 1. 1.]\n"
            "〈개정이유 및 주요내용〉\n"
            "제출 서식에 등록일을 추가하고 접수 담당 기관을 변경함.\n"
            "참고 사항\n원문 링크 안내"
        )

        details = publication_details(Path("."), post, body)

        self.assertEqual(details["major_changes"], "제출 서식에 등록일을 추가하고 접수 담당 기관을 변경함.")
        self.assertEqual(details["publication_number"], "고용노동부령 제405호")
        self.assertEqual(details["promulgation_date"], date(2023, 12, 29))
        self.assertEqual(details["effective_date"], date(2024, 1, 1))
        self.assertIsNone(details["before_text"])
        self.assertIsNone(details["after_text"])
        self.assertIsNone(publication_details(Path("."), post, "붙임과 같이 개정되었습니다."))

    def test_summary_fallback_does_not_use_a_cross_referenced_publication_number(self):
        post = {"title": "업무 시행규칙 일부개정령", "attachments": []}
        body = "〈개정이유 및 주요내용〉\n다른 규정(대통령령 제123호)에 따라 신고 절차를 정비함."

        details = publication_details(Path("."), post, body)

        self.assertIsNone(details["publication_number"])

    def test_summary_fallback_reads_the_promulgation_date_from_the_version_heading(self):
        post = {"title": "업무 시행규칙 일부개정령", "attachments": []}
        body = ("[시행 2024. 1. 1.] [고용노동부령 제405호, 2023. 12. 29., 일부개정]\n"
                "〈개정이유 및 주요내용〉\n제출 서식에 등록일을 추가하고 접수 담당 기관을 변경함.")

        details = publication_details(Path("."), post, body)

        self.assertEqual(details["promulgation_date"], date(2023, 12, 29))
        self.assertEqual(details["effective_date"], date(2024, 1, 1))

    def test_version_excerpt_only_uses_annotations_for_the_promulgated_version(self):
        original = (
            "업무 시행규칙\n[시행 2024. 1. 1.] [고용노동부령 제405호, 2023. 12. 29., 일부개정]\n"
            "제1조(종전 규정) 종전 문구. <개정 2022. 4. 1.>\n"
            "제2조(접수) 본문에서 확인한 요건. <개정 2021. 7. 6.,\n2023. 12. 29.>\n"
            "부칙 <제405호, 2023. 12. 29.>\n"
            "제1조(다른 법령의 개정) 다른 법령에만 적용. <개정 2023. 12. 29.>"
        )

        summary = version_excerpt(original, "업무 시행규칙")

        self.assertIn("제2조(접수) — 본문에서 확인한 요건.", summary)
        self.assertNotIn("종전 문구", summary)
        self.assertNotIn("다른 법령에만 적용", summary)
        self.assertIsNone(version_excerpt(original, "업무 시행령"))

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

    def test_annex_comparison_keeps_labels_and_changed_values(self):
        def table(old, new):
            return {"type": "table", "rows": [
                {"cells": [{"column_index": col, "text": value} for col, value in enumerate(row)]}
                for row in [
                    ("직 급 별", "현 행", "개정안", "증 감"),
                    ("총계", old, new, "+1"),
                    ("일반직 계", "10", "10", ""),
                    ("ㆍ", "ㆍ", "ㆍ", ""),
                ]
            ]}

        document = {"sections": [{"elements": [
            {"type": "paragraph", "text": "신·구정원대비표, 별첨"},
            {"type": "paragraph", "text": "[별표 4]"},
            table("12", "13"),
            {"type": "paragraph", "text": "신·구정원대비표"},
            {"type": "paragraph", "text": "[별표 5]"},
            table("659", "660"),
            {"type": "paragraph", "text": "[별표 6]"},
            table("664", "665"),
        ]}]}

        self.assertEqual(list(annex_comparison_pairs(document)), [
            ("[별표 5]\n총계: 659", "[별표 5]\n총계: 660"),
            ("[별표 6]\n총계: 664", "[별표 6]\n총계: 665"),
        ])
