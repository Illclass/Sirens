import unittest
from io import BytesIO
from types import SimpleNamespace
from zipfile import ZipFile
from unittest.mock import patch

import pymupdf

from app.documents.chunkers.instruction import chunk_document
from app.documents.chunkers.instruction_layout import delegation_table_header
from app.documents.chunkers.legal import PDF_FOOTER, table_items
from app.documents.instruction_legacy import extract_legacy
from app.documents.pdf.moel.instruction import comparison_continuations, landscape_reading_order
from app.documents.pdf.moel.instruction_tables import detect_instruction_tables, link_merged_cells


class InstructionDocumentTests(unittest.TestCase):
    def test_delegation_header_carries_numbered_column_labels_and_cell_ids(self):
        cells = [
            {"column_index": 1, "text": "위임전결권자", "col_span": 2, "cell_id": "group"},
            {"column_index": 1, "text": "과장", "col_span": 1, "cell_id": "chief"},
        ]
        table = {"rows": [{"cells": [cell]} for cell in cells]}
        self.assertEqual(delegation_table_header(table), ("열 2~3: 위임전결권자 | 열 2: 과장", ["group", "chief"]))
        self.assertIsNone(delegation_table_header({"rows": table["rows"][1:]}))

    def test_landscape_reads_left_column_before_higher_right_table(self):
        left_title = {"type": "paragraph", "text": "고시 제목", "bbox": [30, 40, 300, 55]}
        left_table = {"type": "table", "bbox": [30, 100, 350, 300]}
        right_table = {"type": "table", "bbox": [450, 20, 800, 300]}
        page = {"width": 840, "height": 595, "elements": [right_table, left_title, left_table]}

        self.assertEqual(landscape_reading_order(page), [left_title, left_table, right_table])
        self.assertIsNone(landscape_reading_order({**page, "height": 840}))

    def test_pdf_continuation_keeps_parallel_columns_separate_after_verified_header(self):
        header = {"type": "table", "bbox": [70, 100, 520, 700], "rows": [{"cells": [
            {"text": "현 행", "bbox": [70, 100, 295, 120]},
            {"text": "개 정 안", "bbox": [295, 100, 520, 120]},
        ]}]}
        left = [{"type": "paragraph", "text": value, "bbox": [85, y, 270, y + 12]}
                for value, y in (("공제율", 100), ("19.4", 140))]
        right = [{"type": "paragraph", "text": value, "bbox": [310, y, 510, y + 12]}
                 for value, y in (("공제율", 100), ("17.0", 140))]
        pages = [
            {"page_number": 5, "width": 595, "height": 840, "elements": [header]},
            {"page_number": 6, "width": 595, "height": 840, "elements": [
                left[0], right[0], left[1], right[1],
                {"type": "paragraph", "text": "-6-", "bbox": [280, 790, 310, 802]},
            ]},
        ]
        self.assertEqual(comparison_continuations(pages, is_footer=PDF_FOOTER.fullmatch), {6: (left, right)})
        self.assertEqual(comparison_continuations(pages[1:], is_footer=PDF_FOOTER.fullmatch), {})

    def test_provisions_insertions_and_table_annex_get_distinct_boundaries(self):
        lines = [
            "제1조(목적)이 규정은 업무 절차를 정한다.",
            "제2조(구성) 위원회를 둔다.",
            "제16조제1항제1호부터 제3호까지 중 “공단”을 바꾼다.",
            "제17조제1항에 제5호를 다음과 같이 신설한다.",
            "5. 신설 사항",
            "제36조제1항제2호 각 목 외의 부분 중 문구를 바꾼다.",
            "부 칙",
            "■ 예시 지침 [별표] <개정 2026.10.1>",
        ]
        elements = [{"type": "paragraph", "element_id": f"e{i}", "text": line}
                    for i, line in enumerate(lines)]
        elements.append({
            "type": "table", "element_id": "form",
            "rows": [{"row_index": 0, "cells": [
                {"column_index": 0, "text": "■ 예시 지침 [별지 제1호서식]", "cell_id": "form_c0"},
            ]}],
        })
        source = {
            "source_format": "hwpx", "source_file": "sample.hwpx", "source_sha256": "test",
            "source_url": "https://example.test/post", "attachment_source_url": "https://example.test/file",
            "external_id": "10", "attachment_file_id": "11", "title": "예시 지침",
            "registered_at": "2026-10-01", "sections": [{"section_index": 0, "elements": elements}],
        }

        chunks = chunk_document(source)["chunks"]

        self.assertEqual(
            [(c["chunk_type"], c["article"]) for c in chunks],
            [("article", "제1조"), ("article", "제2조"), ("amendment", "제16조"),
             ("amendment", "제17조"), ("amendment", "제36조"), ("body", None), ("body", None),
             ("table", None)],
        )
        self.assertEqual(chunks[3]["amendment_target"], "제17조제1항에 제5호")
        self.assertTrue(chunks[3]["content"].endswith("5. 신설 사항"))
        self.assertEqual(chunks[-2]["section"], "별표")
        self.assertEqual(chunks[-1]["section"], "별지 제1호서식")
        self.assertEqual(chunks[-1]["source_cell_ids"], ["form_c0"])

    def test_ruled_grid_is_recovered_when_pdf_detector_misses_it(self):
        with pymupdf.open() as document:
            page = document.new_page()

            for y in (100, 130, 160):
                page.draw_line((60, y), (260, y))

            for x in (60, 160, 260):
                page.draw_line((x, 100), (x, 160))

            for x, y, text in ((70, 120, "Industry"), (170, 120, "Rate"),
                               (70, 150, "All"), (170, 150, "10,700")):
                page.insert_text((x, y), text)

            with patch.object(page, "find_tables", return_value=SimpleNamespace(tables=[])):
                table, = detect_instruction_tables(page)

        self.assertEqual([[c["text"] for c in row["cells"]] for row in table["rows"]],
                         [["Industry", "Rate"], ["All", "10,700"]])

    def test_later_pdf_rows_cite_the_vertical_merge_anchor(self):
        table = {"table_id": "p1_t0", "col_count": 2, "rows": [
            {"row_index": 0, "cells": [
                {"column_index": 0, "bbox": [10, 10, 40, 30], "text": "크레인"},
                {"column_index": 1, "bbox": [40, 10, 60, 20], "text": "10톤"},
            ]},
            {"row_index": 1, "cells": [
                {"column_index": 0, "bbox": None, "text": None},
                {"column_index": 1, "bbox": [40, 20, 60, 30], "text": "50톤"},
            ]},
        ]}

        link_merged_cells(table)
        _, later = table_items(table, {}, 1500, include_row_context=True)

        self.assertEqual(table["rows"][1]["cells"][0]["covered_by"], "p1_t0_r0_c0")
        self.assertEqual(later["text"], "열 1: 크레인 | 열 2: 50톤")
        self.assertEqual(later["cell_ids"], ["p1_t0_r0_c0", "p1_t0_r1_c1"])

    def test_xlsx_without_optional_sheet_row_and_cell_refs_is_still_extracted(self):
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        source = BytesIO()

        with ZipFile(source, "w") as workbook:
            workbook.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/'
                                                 'officeDocument/2006/relationships"><sheets>'
                                                 '<sheet r:id="rId1"/></sheets></workbook>')
            workbook.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="rId1" Type="http://'
                                                            'schemas.openxmlformats.org/officeDocument/2006/'
                                                            'relationships/worksheet" Target="worksheets/'
                                                            'sheet1.xml"/></Relationships>')
            workbook.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData><row><c t="inlineStr">'
                                                          '<is><t>안전보건과</t></is></c><c r="B1"><v>2</v></c>'
                                                          '</row></sheetData></worksheet>')

        groups = extract_legacy(source, ".xlsx")["text_groups"]

        self.assertEqual(groups, [["시트", [{"marker": "", "text": "안전보건과 | B1: 2"}]]])

    def test_non_numeric_shared_string_index_reports_the_xlsx_problem(self):
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        source = BytesIO()

        with ZipFile(source, "w") as workbook:
            workbook.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/'
                                                 'officeDocument/2006/relationships"><sheets>'
                                                 '<sheet name="정원" r:id="rId1"/></sheets></workbook>')
            workbook.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="rId1" Type="http://'
                                                            'schemas.openxmlformats.org/officeDocument/2006/'
                                                            'relationships/worksheet" Target="worksheets/'
                                                            'sheet1.xml"/></Relationships>')
            workbook.writestr("xl/sharedStrings.xml", f'<sst {ns}><si><t>안전보건과</t></si></sst>')
            workbook.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData><row r="1">'
                                                          '<c r="A1" t="s"><v>1.0</v></c></row></sheetData></worksheet>')

        with self.assertRaisesRegex(ValueError, "공유 문자열 번호가 올바르지 않습니다"):
            extract_legacy(source, ".xlsx")
