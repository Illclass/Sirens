"""HWPX 본문·표를 공통 문서 JSON으로 추출합니다. 실제 페이지·좌표는 추정하지 않습니다."""
import posixpath
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET


HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HS = "{http://www.hancom.co.kr/hwpml/2011/section}"
HC = "{http://www.hancom.co.kr/hwpml/2011/core}"
OPF = "{http://www.idpf.org/2007/opf/}"
MAX_XML_BYTES = 32 * 1024 * 1024
MAX_TABLE_CELLS = 100_000


class XmlBuilder(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise ValueError("HWPX XML의 DTD는 지원하지 않습니다.")


def read_xml(archive, name):
    info = archive.getinfo(name)

    if info.file_size > MAX_XML_BYTES or info.flag_bits & 1:
        raise ValueError("HWPX XML 크기 또는 암호화 설정을 확인하세요.")

    return ET.fromstring(archive.read(info), parser=ET.XMLParser(target=XmlBuilder()))


def section_paths(archive):
    package = read_xml(archive, "Contents/content.hpf")
    items = {item.get("id"): item.get("href") for item in package.findall(f"{OPF}manifest/{OPF}item")}
    paths = []

    for item in package.findall(f"{OPF}spine/{OPF}itemref"):
        href = items.get(item.get("idref"))

        if not href:
            raise ValueError("HWPX 문서 순서에 대응하는 파일이 없습니다.")

        parsed = urlsplit(href)

        if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
            raise ValueError("HWPX 내부 파일 경로가 올바르지 않습니다.")

        name = unquote(parsed.path)
        candidates = [posixpath.normpath(name), posixpath.normpath(posixpath.join("Contents", name))]
        path = next((candidate for candidate in candidates if candidate in archive.namelist()
                     and not candidate.startswith(("/", "../")) and "\\" not in candidate), None)

        if path is None or path in paths:
            raise ValueError("HWPX 내부 파일이 없거나 문서 순서가 중복됐습니다.")

        paths.append(path)

    return paths


def text_content(element):
    parts = [element.text or ""]
    separators = {
        HP + "lineBreak": "\n",
        HP + "tab": "\t",
        HP + "nbSpace": "\u00a0",
        HP + "fwSpace": "\u3000",
    }

    for child in element:
        parts.append(separators[child.tag] if child.tag in separators else text_content(child))
        parts.append(child.tail or "")

    return "".join(parts)


def extract_elements(container, prefix):
    elements = []

    for index, paragraph in enumerate(container.findall(HP + "p")):
        elements.extend(extract_paragraph(paragraph, f"{prefix}_p{index}"))

    for index, element in enumerate(elements):
        element["reading_order"] = index

    return elements


def extract_paragraph(paragraph, prefix):
    elements = []
    parts = []

    def flush_text():
        text = "".join(parts).strip()
        parts.clear()

        if text:
            elements.append({
                "type": "paragraph",
                "text": text,
                "source_block_ids": [],
            })

    def visit(node):
        if node.tag in {HP + "header", HP + "footer", HP + "secPr", HP + "linesegarray"}:
            return

        if node.tag == HP + "t":
            parts.append(text_content(node))
            return

        if node.tag == HP + "tbl":
            flush_text()
            elements.append(extract_table(node, f"{prefix}_e{len(elements)}"))
            return

        if node.tag == HP + "p":
            flush_text()
            elements.extend(extract_paragraph(node, f"{prefix}_nested{len(elements)}"))
            return

        if node.tag == HP + "pic":
            flush_text()
            image = node.find(".//" + HC + "img")
            elements.append({
                "type": "image",
                "text": None,
                "status": "unprocessed",
                "source_image_id": image.get("binaryItemIDRef") if image is not None else None,
                "width": None,
                "height": None,
            })
            return

        if node.tag.rsplit("}", 1)[-1] == "switch":
            branches = list(node)
            default = next((child for child in branches if child.tag.rsplit("}", 1)[-1] == "default"), None)

            if default is not None:
                visit(default)
            elif branches:
                visit(branches[0])

            return

        for child in node:
            visit(child)

    for child in paragraph:
        visit(child)

    flush_text()

    for index, element in enumerate(elements):
        element.setdefault("element_id", f"{prefix}_e{index}")
        element.setdefault("source_paragraph_id", paragraph.get("id"))
        element.update(page_number=None, bbox=None, reading_order=index)

    return elements


def extract_table(table, table_id):
    row_count = int(table.get("rowCnt", "0"))
    col_count = int(table.get("colCnt", "0"))

    if row_count < 1 or col_count < 1 or row_count * col_count > MAX_TABLE_CELLS:
        raise ValueError("HWPX 표의 행·열 개수가 올바르지 않습니다.")

    grid = [[None] * col_count for _ in range(row_count)]

    for row in table.findall(HP + "tr"):
        for cell in row.findall(HP + "tc"):
            address = cell.find(HP + "cellAddr")
            span = cell.find(HP + "cellSpan")

            if address is None or span is None:
                raise ValueError("HWPX 표 셀의 위치 또는 병합 정보가 없습니다.")

            r, c = int(address.get("rowAddr", "-1")), int(address.get("colAddr", "-1"))
            row_span, col_span = int(span.get("rowSpan", "0")), int(span.get("colSpan", "0"))

            if (r < 0 or c < 0 or row_span < 1 or col_span < 1
                    or r + row_span > row_count or c + col_span > col_count):
                raise ValueError("HWPX 표 셀이 선언된 표 범위를 벗어났습니다.")

            cell_id = f"{table_id}_r{r}_c{c}"
            content = cell.find(HP + "subList")
            elements = extract_elements(content, cell_id) if content is not None else []
            text = "\n".join(element["text"] for element in elements if element["type"] == "paragraph")

            for row_index in range(r, r + row_span):
                for column_index in range(c, c + col_span):
                    if grid[row_index][column_index] is not None:
                        raise ValueError("HWPX 표 셀의 위치 또는 병합 범위가 겹칩니다.")

                    anchor = row_index == r and column_index == c
                    grid[row_index][column_index] = {
                        "column_index": column_index,
                        "text": text if anchor else None,
                        "bbox": None,
                        "cell_id": cell_id if anchor else f"{table_id}_r{row_index}_c{column_index}",
                        "row_span": row_span if anchor else None,
                        "col_span": col_span if anchor else None,
                        "covered_by": None if anchor else cell_id,
                        "elements": elements if anchor else [],
                    }

    if any(cell is None for row in grid for cell in row):
        raise ValueError("HWPX 표에 위치를 확인할 수 없는 빈 셀이 있습니다.")

    return {
        "type": "table",
        "text": None,
        "bbox": None,
        "element_id": table_id,
        "source_table_id": table_id,
        "source_table_xml_id": table.get("id"),
        "status": "unverified",
        "row_count": row_count,
        "col_count": col_count,
        "header_candidate": {"names": [], "external": False, "bbox": None},
        "rows": [{"row_index": index, "cells": cells} for index, cells in enumerate(grid)],
    }


def extract_hwpx(hwpx_path: str | Path) -> dict:
    hwpx_path = Path(hwpx_path)

    if not hwpx_path.is_file():
        raise FileNotFoundError(f"HWPX 파일 없음: {hwpx_path}")

    if hwpx_path.suffix.lower() != ".hwpx":
        raise ValueError("HWPX 파일만 지원합니다.")

    pages = []

    try:
        with zipfile.ZipFile(hwpx_path) as archive:
            for path in section_paths(archive):
                section = read_xml(archive, path)

                if section.tag != HS + "sec":
                    continue

                index = len(pages)
                elements = extract_elements(section, f"s{index}")

                for element in elements:
                    element.update(section_index=index, source_section=path)

                pages.append({
                    "page_number": None,
                    "section_index": index,
                    "source_section": path,
                    "width": None,
                    "height": None,
                    "coordinate_system": "hwpx_logical",
                    "body_font_size": None,
                    "elements": elements,
                    "source_blocks": [],
                    "table_text_links": [],
                    "table_error": None,
                })
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as error:
        raise ValueError("HWPX 압축 파일 또는 XML 구조가 올바르지 않습니다.") from error

    if not pages:
        raise ValueError("HWPX 본문 섹션이 없습니다.")

    return {
        "source_file": str(hwpx_path),
        "source_format": "hwpx",
        "page_count": None,
        "section_count": len(pages),
        "pages": pages,
    }
