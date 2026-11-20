import hashlib
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from app.documents.hwpx import extract_hwpx


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/moel/hwpx"
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
EXPECTED = {
    "revision_20261100199.hwpx": (2, 34, 5, 244, 0),
    "revision_20260800875.hwpx": (2, 20, 2, 80, 0),
    "revision_20260700682.hwpx": (2, 24, 3, 132, 0),
    "revision_20260200904_20260201568.hwpx": (9, 46, 10, 742, 2),
}


def paragraph(text):
    return f'<hp:p id="1"><hp:run><hp:t>{text}</hp:t></hp:run></hp:p>'


def cell(row, column, text, row_span=1, col_span=1):
    return (
        f'<hp:tc><hp:subList>{paragraph(text)}</hp:subList>'
        f'<hp:cellAddr rowAddr="{row}" colAddr="{column}"/>'
        f'<hp:cellSpan rowSpan="{row_span}" colSpan="{col_span}"/></hp:tc>'
    )


def paragraphs(elements):
    for element in elements:
        if element["type"] == "paragraph":
            yield element

        if element["type"] == "table":
            for row in element["rows"]:
                for item in row["cells"]:
                    yield from paragraphs(item["elements"])


class HwpxTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def document(self, contents, *, order=None):
        if isinstance(contents, str):
            contents = {"section0": contents}

        manifest = "".join(f'<opf:item id="{name}" href="Contents/{name}.xml"/>' for name in contents)
        spine = "".join(f'<opf:itemref idref="{name}"/>' for name in (order or contents))
        package = f'<opf:package xmlns:opf="http://www.idpf.org/2007/opf/"><opf:manifest>{manifest}</opf:manifest><opf:spine>{spine}</opf:spine></opf:package>'
        path = self.root / "source.hwpx"

        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("mimetype", "application/hwp+zip")
            archive.writestr("Contents/content.hpf", package)

            for name, body in contents.items():
                section = '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">' + body + '</hs:sec>'
                archive.writestr(f"Contents/{name}.xml", section)

        return path

    def test_real_revision_files_preserve_body_tables_and_all_text_in_order(self):
        sources = json.loads((FIXTURES / "sources.json").read_text())

        for source in sources:
            with self.subTest(fixture=source["fixture"]):
                path = FIXTURES / source["fixture"]
                before = path.read_bytes()
                document = extract_hwpx(path)
                elements = [e for page in document["pages"] for e in page["elements"]]
                tables = [e for e in elements if e["type"] == "table"]
                cells = [c for t in tables for row in t["rows"] for c in row["cells"] if c["covered_by"] is None]
                merged = [c for c in cells if c["row_span"] > 1 or c["col_span"] > 1]

                self.assertEqual(hashlib.sha256(before).hexdigest(), source["sha256"])
                self.assertEqual((document["section_count"], sum(e["type"] == "paragraph" for e in elements),
                                  len(tables), len(cells), len(merged)), EXPECTED[path.name])
                self.assertEqual(elements[0]["text"], "1. 개정이유 및 주요내용")
                self.assertTrue(any("부칙" in re.sub(r"\s+", "", e["text"])
                                    for e in elements if e["type"] == "paragraph"))

                with zipfile.ZipFile(path) as archive:
                    xml_roots = [ET.fromstring(archive.read(page["source_section"])) for page in document["pages"]]

                original_text = "".join("".join(node.itertext()) for root in xml_roots for node in root.iter(HP + "t"))
                extracted_text = "".join(p["text"] for page in document["pages"] for p in paragraphs(page["elements"]))
                self.assertEqual(re.sub(r"\s+", "", extracted_text), re.sub(r"\s+", "", original_text))

                xml_tables = [table for root in xml_roots for table in root.iter(HP + "tbl")]

                for expected, actual in zip(xml_tables, tables):
                    self.assertEqual((actual["row_count"], actual["col_count"]),
                                     (int(expected.get("rowCnt")), int(expected.get("colCnt"))))

                    for row in expected.findall(HP + "tr"):
                        for source_cell in row.findall(HP + "tc"):
                            address = source_cell.find(HP + "cellAddr")
                            span = source_cell.find(HP + "cellSpan")
                            result = actual["rows"][int(address.get("rowAddr"))]["cells"][int(address.get("colAddr"))]
                            self.assertEqual((result["row_span"], result["col_span"]),
                                             (int(span.get("rowSpan")), int(span.get("colSpan"))))

                self.assertIsNone(document["page_count"])
                self.assertTrue(all(page["page_number"] is None for page in document["pages"]))
                self.assertTrue(all(e["bbox"] is None and e["page_number"] is None for e in elements))
                self.assertEqual(extract_hwpx(path), document)
                self.assertEqual(path.read_bytes(), before)
                json.dumps(document, ensure_ascii=False)

    def test_actual_four_column_merges_keep_one_anchor_and_references(self):
        document = extract_hwpx(FIXTURES / "revision_20260200904_20260201568.hwpx")
        merged = []

        for page in document["pages"]:
            for table in page["elements"]:
                if table["type"] != "table":
                    continue

                for row in table["rows"]:
                    if row["cells"][0]["col_span"] == 4:
                        anchor = row["cells"][0]
                        merged.append(anchor["text"])
                        self.assertEqual(anchor["row_span"], 1)
                        self.assertTrue(all(c["text"] is None and c["covered_by"] == anchor["cell_id"]
                                            for c in row["cells"][1:]))

        self.assertEqual(merged, ["노동위원회 사무처와 사무국 공무원 정원표(제24조제3항 본문 관련)",
                                  "노동위원회 사무처와 사무국 공무원 정원표(제24조제3항 단서 관련)"])

    def test_manifest_order_is_used_instead_of_file_name_order(self):
        path = self.document({"chapter2": paragraph("둘째"), "chapter1": paragraph("첫째")},
                             order=["chapter1", "chapter2"])
        document = extract_hwpx(path)

        self.assertEqual([page["elements"][0]["text"] for page in document["pages"]], ["첫째", "둘째"])

    def test_inline_table_and_vertical_horizontal_merges_are_not_duplicated(self):
        table = '<hp:tbl rowCnt="2" colCnt="3"><hp:tr>' + cell(0, 0, "병합", 2, 2) + cell(0, 2, "위") + '</hp:tr><hp:tr>' + cell(1, 2, "아래") + '</hp:tr></hp:tbl>'
        path = self.document('<hp:p><hp:run><hp:t>앞</hp:t>' + table + '<hp:t>뒤</hp:t></hp:run></hp:p>')
        elements = extract_hwpx(path)["pages"][0]["elements"]

        self.assertEqual([e["type"] for e in elements], ["paragraph", "table", "paragraph"])
        self.assertEqual([elements[0]["text"], elements[2]["text"]], ["앞", "뒤"])
        anchor = elements[1]["rows"][0]["cells"][0]
        self.assertEqual((anchor["row_span"], anchor["col_span"]), (2, 2))

        for r, c in [(0, 1), (1, 0), (1, 1)]:
            covered = elements[1]["rows"][r]["cells"][c]
            self.assertIsNone(covered["text"])
            self.assertEqual(covered["covered_by"], anchor["cell_id"])

        self.assertEqual([p["text"] for p in paragraphs(elements)], ["앞", "병합", "위", "아래", "뒤"])

    def test_nested_table_stays_inside_its_cell(self):
        nested = '<hp:tbl rowCnt="1" colCnt="1"><hp:tr>' + cell(0, 0, "안쪽") + '</hp:tr></hp:tbl>'
        outer_cell = cell(0, 0, "바깥").replace('</hp:subList>', '<hp:p><hp:run>' + nested + '</hp:run></hp:p></hp:subList>')
        table = '<hp:tbl rowCnt="1" colCnt="1"><hp:tr>' + outer_cell + '</hp:tr></hp:tbl>'
        path = self.document('<hp:p><hp:run>' + table + '</hp:run></hp:p>')
        elements = extract_hwpx(path)["pages"][0]["elements"]

        self.assertEqual(len(elements), 1)
        self.assertEqual(elements[0]["rows"][0]["cells"][0]["text"], "바깥")
        self.assertEqual([p["text"] for p in paragraphs(elements)], ["바깥", "안쪽"])

    def test_text_controls_and_uncertain_title_are_preserved(self):
        text = '제1조<hp:tab/>본문<hp:lineBreak/>다음<hp:nbSpace/>줄'
        path = self.document(paragraph(text))
        element = extract_hwpx(path)["pages"][0]["elements"][0]

        self.assertEqual(element["type"], "paragraph")
        self.assertEqual(element["text"], "제1조\t본문\n다음\u00a0줄")

    def test_headers_and_footers_do_not_pollute_body(self):
        control = '<hp:ctrl><hp:header><hp:subList>' + paragraph("머리말") + '</hp:subList></hp:header></hp:ctrl>'
        path = self.document('<hp:p><hp:run>' + control + '<hp:t>본문</hp:t></hp:run></hp:p>')

        self.assertEqual(extract_hwpx(path)["pages"][0]["elements"][0]["text"], "본문")

    def test_invalid_merge_ranges_overlaps_and_holes_are_rejected(self):
        for cells in [cell(0, 0, "범위", 2, 1), cell(0, 0, "겹침") * 2, cell(0, 1, "빈칸")]:
            with self.subTest(cells=cells):
                path = self.document('<hp:p><hp:run><hp:tbl rowCnt="1" colCnt="2"><hp:tr>' + cells + '</hp:tr></hp:tbl></hp:run></hp:p>')

                with self.assertRaises(ValueError):
                    extract_hwpx(path)

    def test_corrupt_file_does_not_modify_input_and_can_be_replaced_then_retried(self):
        path = self.root / "source.hwpx"
        path.write_bytes(b"interrupted download")

        with self.assertRaises(ValueError):
            extract_hwpx(path)

        self.assertEqual(path.read_bytes(), b"interrupted download")
        self.assertEqual(extract_hwpx(self.document(paragraph("복구")))["pages"][0]["elements"][0]["text"], "복구")

    def test_dtd_duplicate_spine_and_bad_xml_are_rejected(self):
        path = self.document({"section0": paragraph("내용")}, order=["section0", "section0"])

        with self.assertRaises(ValueError):
            extract_hwpx(path)

        for contents in ['<!DOCTYPE hs:sec [<!ENTITY test "expanded">]><hs:sec/>', '<broken>']:
            path = self.document(contents)

            with self.assertRaises(ValueError):
                extract_hwpx(path)

    def test_xml_doctype_is_rejected_before_entity_expansion(self):
        path = self.document(paragraph("내용"))

        with zipfile.ZipFile(path) as archive:
            entries = {name: archive.read(name) for name in archive.namelist()}

        entries['Contents/section0.xml'] = (
            '<!DOCTYPE sec [<!ENTITY test "expanded">]>'
            '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section">&test;</hs:sec>'
        ).encode()

        with zipfile.ZipFile(path, 'w') as archive:
            for name, contents in entries.items():
                archive.writestr(name, contents)

        with self.assertRaisesRegex(ValueError, 'DTD'):
            extract_hwpx(path)

    def test_alternative_content_uses_only_one_representation(self):
        switch = '<hp:switch><hp:case>' + paragraph('선택 표현') + '</hp:case><hp:default>' + paragraph('기본 표현') + '</hp:default></hp:switch>'
        path = self.document('<hp:p><hp:run>' + switch + '</hp:run></hp:p>')
        document = extract_hwpx(path)

        self.assertEqual([e['text'] for e in document['pages'][0]['elements']], ['기본 표현'])

    def test_missing_file_and_legacy_hwp_are_rejected(self):
        with self.assertRaises(FileNotFoundError):
            extract_hwpx(self.root / "missing.hwpx")

        path = self.root / "source.hwp"
        path.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1"))

        with self.assertRaises(ValueError):
            extract_hwpx(path)
