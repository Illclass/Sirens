"""훈령·예규·고시의 HWP 본문과 XLSX 셀 원문을 읽고 청킹합니다."""
import hashlib
import json
import posixpath
from uuid import NAMESPACE_URL, uuid5
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from app.documents.chunkers.legal import MAX_SIZE, batches
from app.documents.hwp_text import read_hwp_paragraphs


LEGACY_EXTRACTION_VERSIONS = {".hwp": "hwp-text-v1", ".xlsx": "xlsx-cell-text-v1"}
LEGACY_CHUNK_VERSION = "instruction-legacy-text-v1"
SHEET_NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
RELATIONSHIP_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MAX_XML_BYTES = 64 * 1024 * 1024


def spreadsheet_groups(source):
    remaining = MAX_XML_BYTES

    with ZipFile(source) as archive:
        def parse(path):
            nonlocal remaining

            info = archive.getinfo(path)

            if info.file_size > remaining:
                raise ValueError("XLSX 원본의 XML 크기가 추출 한도를 초과했습니다.")

            remaining -= info.file_size
            return ET.fromstring(archive.read(info))

        shared = []

        if "xl/sharedStrings.xml" in archive.namelist():
            shared = ["".join(node.text or "" for node in item.findall(".//x:t", SHEET_NS))
                      for item in parse("xl/sharedStrings.xml").findall("x:si", SHEET_NS)]

        paths = {item.get("Id"): item.get("Target") for item in parse("xl/_rels/workbook.xml.rels")
                 if (item.get("Type") or "").endswith("/worksheet") and item.get("TargetMode") != "External"}

        for sheet in parse("xl/workbook.xml").findall(".//x:sheet", SHEET_NS):
            target = paths.get(sheet.get(RELATIONSHIP_NS + "id"))

            if not target:
                continue

            path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
            rows = []

            for row in parse(path).findall("x:sheetData/x:row", SHEET_NS):
                cells = []

                for cell in row.findall("x:c", SHEET_NS):
                    style = cell.get("t")
                    value = cell.findtext("x:v", default="", namespaces=SHEET_NS)

                    if style == "s" and value:
                        index = int(value) if value.strip().isdigit() else -1

                        if not 0 <= index < len(shared):
                            raise ValueError("XLSX 공유 문자열 번호가 올바르지 않습니다.")

                        value = shared[index]
                    elif style == "inlineStr":
                        value = "".join(node.text or "" for node in cell.findall(".//x:t", SHEET_NS))
                    elif not value and (formula := cell.findtext("x:f", namespaces=SHEET_NS)):
                        value = "=" + formula

                    if value.strip():
                        # 셀·행 번호(r)는 선택 속성이라 없으면 번호 없이 값만 남깁니다.
                        ref = cell.get("r")
                        cells.append(f"{ref}: {value.strip()}" if ref else value.strip())

                if cells:
                    number = row.get("r")
                    rows.append({"marker": f"행 {number}: " if number else "", "text": " | ".join(cells)})

            if rows:
                name = sheet.get("name")
                yield [f"시트 {name}" if name else "시트", rows]


def extract_legacy(source, suffix):
    if suffix == ".hwp":
        groups = [["", [{"text": text} for text in read_hwp_paragraphs(source)]]]
    else:
        try:
            groups = list(spreadsheet_groups(source))
        except (BadZipFile, ET.ParseError, KeyError) as error:
            raise ValueError("XLSX 원본에서 시트와 셀을 읽을 수 없습니다.") from error

    if not any(rows for _, rows in groups):
        raise ValueError("첨부 원문에 추출 가능한 본문이나 셀이 없습니다.")

    return {"text_groups": groups}


def chunk_legacy(document):
    """복구 SQL과 같은 청킹 ID를 사용해 같은 원문을 배치에서 다시 만나도 청크를 재사용합니다."""
    fields = {key: document[key] for key in ("external_id", "attachment_file_id", "source_format", "source_file",
                                            "source_sha256", "source_url", "attachment_source_url")}
    prefix = document["title"] + "\n" + document["original_filename"]
    texts = []

    for heading, rows in document["text_groups"]:
        context = "\n".join(part for part in (prefix, heading) if part)
        texts.extend(context + "\n\n" + "\n".join(item["text"] for item in batch)
                     for batch in batches(rows, MAX_SIZE - len(context) - 2))

    raw = json.dumps([document["extraction_version"], LEGACY_CHUNK_VERSION, fields["source_sha256"],
                      fields["external_id"], fields["attachment_file_id"], texts], ensure_ascii=False)
    fingerprint = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    chunks = [
        {"chunk_id": str(uuid5(NAMESPACE_URL, f"sirens-instruction:{fingerprint}:{index}")), "chunk_index": index,
         "text": text, "input_hash": fingerprint, "chunk_version": LEGACY_CHUNK_VERSION}
        for index, text in enumerate(texts)
    ]
    return {**fields, "chunks": chunks, "chunk_count": len(chunks),
            "input_hash": fingerprint, "chunk_version": LEGACY_CHUNK_VERSION}
