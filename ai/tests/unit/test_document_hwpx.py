import hashlib
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from app.documents.hwpx import EXTRACTION_VERSION, extract_hwpx


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/moel/hwpx"
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HH = "{http://www.hancom.co.kr/hwpml/2011/head}"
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

    def assert_no_pdf_fields(self, value):
        fields = {"pages", "page_count", "page_number", "bbox", "width", "height", "coordinate_system",
                  "body_font_size", "source_blocks", "source_block_ids", "table_text_links", "table_error",
                  "header_candidate"}

        if isinstance(value, dict):
            self.assertFalse(fields & value.keys())

            for item in value.values():
                self.assert_no_pdf_fields(item)
        elif isinstance(value, list):
            for item in value:
                self.assert_no_pdf_fields(item)

    def document(self, contents, *, order=None, char_styles=None):
        if isinstance(contents, str):
            contents = {"section0": contents}

        manifest = "".join(f'<opf:item id="{name}" href="Contents/{name}.xml"/>' for name in contents)
        spine = "".join(f'<opf:itemref idref="{name}"/>' for name in (order or contents))
        package = f'<opf:package xmlns:opf="http://www.idpf.org/2007/opf/"><opf:manifest>{manifest}</opf:manifest><opf:spine>{spine}</opf:spine></opf:package>'
        path = self.root / "source.hwpx"

        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("mimetype", "application/hwp+zip")
            archive.writestr("Contents/content.hpf", package)

            if char_styles is not None:
                header = '<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"><hh:refList><hh:charProperties>' + char_styles + '</hh:charProperties></hh:refList></hh:head>'
                archive.writestr("Contents/header.xml", header)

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
                elements = [e for page in document["sections"] for e in page["elements"]]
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
                    xml_roots = [ET.fromstring(archive.read(page["source_section"])) for page in document["sections"]]

                original_text = "".join("".join(node.itertext()) for root in xml_roots for node in root.iter(HP + "t"))
                extracted_text = "".join(p["text"] for page in document["sections"] for p in paragraphs(page["elements"]))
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

                self.assertEqual(document["source_sha256"], source["sha256"])
                self.assertEqual(document["mime_type"], "application/hwp+zip")
                self.assertEqual(document["extraction_version"], EXTRACTION_VERSION)
                self.assertEqual(document["source_file"], str(path))
                self.assert_no_pdf_fields(document)
                self.assertEqual(extract_hwpx(path), document)
                self.assertEqual(path.read_bytes(), before)
                json.dumps(document, ensure_ascii=False)

    def test_actual_four_column_merges_keep_one_anchor_and_references(self):
        document = extract_hwpx(FIXTURES / "revision_20260200904_20260201568.hwpx")
        merged = []

        for page in document["sections"]:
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

    def test_actual_character_styles_match_xml_in_body_and_table_cells(self):
        for name in EXPECTED:
            with self.subTest(fixture=name):
                path = FIXTURES / name
                document = extract_hwpx(path)

                with zipfile.ZipFile(path) as archive:
                    header = ET.fromstring(archive.read("Contents/header.xml"))

                styles = {char.get("id"): char for char in header.iter(HH + "charPr")}
                body = [e for section in document["sections"] for e in section["elements"] if e["type"] == "paragraph"]
                titles = [p for p in body if p["text"] in {"1. 개정이유 및 주요내용", "2. 참고사항"}]

                self.assertEqual(len(titles), 2)
                self.assertTrue(all(p["font_size"] == 15 and p["bold"] for p in titles))
                self.assertTrue(any(p["font_size"] == 14 and not p["bold"] for p in body))
                self.assertTrue(any(p["font_size"] == 16 and p["bold"] for p in body))
                supplementary = next(p for p in body if re.sub(r"\s+", "", p["text"]) == "부칙")
                self.assertEqual((supplementary["font_size"], supplementary["bold"]), (14, True))

                for section in document["sections"]:
                    for item in paragraphs(section["elements"]):
                        self.assertEqual("".join(span["text"] for span in item["spans"]), item["text"])

                        for span in item["spans"]:
                            source = styles[span["char_style_id"]]
                            self.assertEqual(span["font_size"], int(source.get("height")) / 100)
                            self.assertEqual(span["bold"], source.find(HH + "bold") is not None)

    def test_mixed_styles_keep_exact_text_without_marking_whole_paragraph_bold(self):
        styles = '<hh:charPr id="1" height="1400"/><hh:charPr id="2" height="1550"><hh:bold/></hh:charPr>'
        body = '<hp:p><hp:run charPrIDRef="1"><hp:t>  일반<hp:tab/></hp:t></hp:run><hp:run charPrIDRef="2"><hp:t>강조</hp:t></hp:run><hp:run charPrIDRef="1"><hp:t><hp:lineBreak/>본문  </hp:t></hp:run></hp:p>'
        item = extract_hwpx(self.document(body, char_styles=styles))["sections"][0]["elements"][0]

        self.assertEqual(item["text"], "일반\t강조\n본문")
        self.assertEqual(item["spans"], [
            {"text": "일반\t", "char_style_id": "1", "font_size": 14, "bold": False},
            {"text": "강조", "char_style_id": "2", "font_size": 15.5, "bold": True},
            {"text": "\n본문", "char_style_id": "1", "font_size": 14, "bold": False},
        ])
        self.assertNotIn("font_size", item)
        self.assertNotIn("bold", item)

    def test_unknown_styles_do_not_fabricate_size_or_bold(self):
        body = '<hp:p><hp:run charPrIDRef="missing"><hp:t>미확인</hp:t></hp:run></hp:p>'

        for styles in [None, '<hh:charPr id="1" height="1400"/>']:
            with self.subTest(styles=styles):
                item = extract_hwpx(self.document(body, char_styles=styles))["sections"][0]["elements"][0]
                self.assertEqual(item["spans"], [{"text": "미확인", "char_style_id": "missing"}])
                self.assertNotIn("font_size", item)
                self.assertNotIn("bold", item)

    def test_inline_and_nested_tables_do_not_leak_character_styles(self):
        styles = '<hh:charPr id="1" height="1400"/><hh:charPr id="2" height="1600"><hh:bold/></hh:charPr>'
        nested = '<hp:tbl rowCnt="1" colCnt="1"><hp:tr>' + cell(0, 0, "안쪽").replace('<hp:run>', '<hp:run charPrIDRef="1">') + '</hp:tr></hp:tbl>'
        outer_cell = cell(0, 0, "바깥").replace('<hp:run>', '<hp:run charPrIDRef="2">')
        outer_cell = outer_cell.replace('</hp:subList>', '<hp:p><hp:run>' + nested + '</hp:run></hp:p></hp:subList>')
        table = '<hp:tbl rowCnt="1" colCnt="1"><hp:tr>' + outer_cell + '</hp:tr></hp:tbl>'
        body = '<hp:p><hp:run charPrIDRef="1"><hp:t>앞</hp:t>' + table + '<hp:t>뒤</hp:t></hp:run></hp:p>'
        items = list(paragraphs(extract_hwpx(self.document(body, char_styles=styles))["sections"][0]["elements"]))

        self.assertEqual([(p["text"], p["font_size"], p["bold"]) for p in items],
                         [("앞", 14, False), ("바깥", 16, True), ("안쪽", 14, False), ("뒤", 14, False)])

    def test_manifest_order_is_used_instead_of_file_name_order(self):
        path = self.document({"chapter2": paragraph("둘째"), "chapter1": paragraph("첫째")},
                             order=["chapter1", "chapter2"])
        document = extract_hwpx(path)

        self.assertEqual([page["elements"][0]["text"] for page in document["sections"]], ["첫째", "둘째"])

    def test_inline_table_and_vertical_horizontal_merges_are_not_duplicated(self):
        table = '<hp:tbl rowCnt="2" colCnt="3"><hp:tr>' + cell(0, 0, "병합", 2, 2) + cell(0, 2, "위") + '</hp:tr><hp:tr>' + cell(1, 2, "아래") + '</hp:tr></hp:tbl>'
        path = self.document('<hp:p><hp:run><hp:t>앞</hp:t>' + table + '<hp:t>뒤</hp:t></hp:run></hp:p>')
        elements = extract_hwpx(path)["sections"][0]["elements"]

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
        elements = extract_hwpx(path)["sections"][0]["elements"]

        self.assertEqual(len(elements), 1)
        self.assertEqual(elements[0]["rows"][0]["cells"][0]["text"], "바깥")
        self.assertEqual([p["text"] for p in paragraphs(elements)], ["바깥", "안쪽"])

    def test_text_controls_and_uncertain_title_are_preserved(self):
        text = '제1조<hp:tab/>본문<hp:lineBreak/>다음<hp:nbSpace/>줄'
        path = self.document(paragraph(text))
        element = extract_hwpx(path)["sections"][0]["elements"][0]

        self.assertEqual(element["type"], "paragraph")
        self.assertEqual(element["text"], "제1조\t본문\n다음\u00a0줄")

    def test_headers_and_footers_do_not_pollute_body(self):
        control = '<hp:ctrl><hp:header><hp:subList>' + paragraph("머리말") + '</hp:subList></hp:header></hp:ctrl>'
        path = self.document('<hp:p><hp:run>' + control + '<hp:t>본문</hp:t></hp:run></hp:p>')

        self.assertEqual(extract_hwpx(path)["sections"][0]["elements"][0]["text"], "본문")

    def test_image_reference_is_retained_without_pdf_geometry(self):
        image = '<hp:pic xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core"><hc:img binaryItemIDRef="image1"/></hp:pic>'
        path = self.document('<hp:p><hp:run>' + image + '</hp:run></hp:p>')
        document = extract_hwpx(path)
        element = document['sections'][0]['elements'][0]

        self.assertEqual(element['type'], 'image')
        self.assertEqual(element['source_image_id'], 'image1')
        self.assertEqual(element['source_section'], 'Contents/section0.xml')
        self.assert_no_pdf_fields(document)

    def test_database_file_metadata_is_available_without_page_placeholders(self):
        path = self.document(paragraph('DB 적재용 원문'))
        document = extract_hwpx(path)

        self.assertEqual(document['source_file'], str(path))
        self.assertEqual(document['source_sha256'], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(document['mime_type'], 'application/hwp+zip')
        self.assertEqual(document['extraction_version'], EXTRACTION_VERSION)
        self.assertEqual(document['section_count'], len(document['sections']))

        path.write_bytes(path.read_bytes() + b'\n')
        changed = extract_hwpx(path)
        self.assertNotEqual(changed['source_sha256'], document['source_sha256'])
        self.assertEqual(changed['sections'], document['sections'])
        self.assertEqual(changed, extract_hwpx(path))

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
        self.assertEqual(extract_hwpx(self.document(paragraph("복구")))["sections"][0]["elements"][0]["text"], "복구")

    def test_dtd_duplicate_spine_and_bad_xml_are_rejected(self):
        path = self.document({"section0": paragraph("내용")}, order=["section0", "section0"])

        with self.assertRaises(ValueError):
            extract_hwpx(path)

        for contents in ['<!DOCTYPE hs:sec [<!ENTITY test "expanded">]><hs:sec/>', '<broken>']:
            path = self.document(contents)

            with self.assertRaises(ValueError):
                extract_hwpx(path)

    def test_script_in_spine_is_skipped_without_parsing_as_xml(self):
        path = self.document(paragraph("본문"))

        with zipfile.ZipFile(path) as archive:
            entries = {name: archive.read(name) for name in archive.namelist()}

        entries["Contents/content.hpf"] = entries["Contents/content.hpf"].replace(
            b"</opf:manifest>", b'<opf:item id="script" href="Scripts/headerScripts.js"/></opf:manifest>',
        ).replace(b"</opf:spine>", b'<opf:itemref idref="script"/></opf:spine>')
        entries["Scripts/headerScripts.js"] = b"var value = 1;"

        with zipfile.ZipFile(path, "w") as archive:
            for name, contents in entries.items():
                archive.writestr(name, contents)

        document = extract_hwpx(path)
        self.assertEqual(document["section_count"], 1)
        self.assertEqual(document["sections"][0]["elements"][0]["text"], "본문")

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

        self.assertEqual([e['text'] for e in document['sections'][0]['elements']], ['기본 표현'])

    def test_missing_file_and_legacy_hwp_are_rejected(self):
        with self.assertRaises(FileNotFoundError):
            extract_hwpx(self.root / "missing.hwpx")

        path = self.root / "source.hwp"
        path.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1"))

        with self.assertRaises(ValueError):
            extract_hwpx(path)
