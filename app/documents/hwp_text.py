"""HWP 5.0 첨부의 본문 문단과 표 추출"""
import re
import struct
import zlib

from olefile import OleFileIO


MAX_SECTION_BYTES = 16 * 1024 * 1024
PARAGRAPH_TEXT = 67
TABLE_CELL = 72
TABLE = 77
WIDE_CONTROLS = set(range(1, 10)) | {11, 12} | set(range(14, 24))
CONTROL_TEXT = {9: " ", 10: "\n", 24: "-", 30: " ", 31: " "}


def paragraph_text(data):
    text = bytearray()
    index = 0

    while index < len(data):
        code, = struct.unpack_from("<H", data, index)
        width = 16 if code in WIDE_CONTROLS else 2

        if index + width > len(data):
            raise ValueError("HWP 문단 제어 문자가 잘렸습니다.")

        if code >= 32:
            text.extend(data[index:index + 2])
        elif code in CONTROL_TEXT:
            text.extend(CONTROL_TEXT[code].encode("utf-16-le"))

        index += width

    return text.decode("utf-16-le").strip()


def section_records(data):
    offset = 0

    while offset < len(data):
        header, = struct.unpack_from("<I", data, offset)
        offset += 4
        size = header >> 20

        # 크기 필드가 가득 차면 뒤의 4바이트에 실제 길이가 들어갑니다.
        if size == 0xFFF:
            size, = struct.unpack_from("<I", data, offset)
            offset += 4

        end = offset + size

        if end > len(data):
            raise ValueError("HWP 본문 레코드가 잘렸습니다.")

        yield header & 0x3FF, (header >> 10) & 0x3FF, data[offset:end]
        offset = end


def section_paragraphs(data):
    for tag, _, record in section_records(data):
        if tag == PARAGRAPH_TEXT and (text := paragraph_text(record)):
            yield text


def section_two_column_tables(data):
    rows = None
    table_level = -1
    cell_lines = None

    for tag, level, record in section_records(data):
        if rows is not None and (level < table_level or (level == table_level and tag == TABLE)):
            yield {"type": "table", "rows": [{"cells": cells} for cells in rows]}
            rows = cell_lines = None

        if tag == TABLE and rows is None:
            row_count, columns = struct.unpack_from("<HH", record, 4)

            if row_count >= 2 and columns == 2:
                rows = [[] for _ in range(row_count)]
                table_level = level
        elif rows is not None and tag == TABLE_CELL and level == table_level:
            cell_lines = None

            if len(record) < 34:
                continue

            # 문단 리스트 헤더 다음에 셀의 열·행 주소와 병합 범위가 이어집니다.
            col, row, col_span, row_span = struct.unpack_from("<HHHH", record, 8)

            if col < 2 and row < len(rows):
                cell_lines = []
                rows[row].append({
                    "column_index": col, "col_span": col_span, "row_span": row_span, "paragraphs": cell_lines,
                })
        elif cell_lines is not None and tag == PARAGRAPH_TEXT and level == table_level + 1:
            if text := paragraph_text(record):
                cell_lines.append(text)

    if rows is not None:
        yield {"type": "table", "rows": [{"cells": cells} for cells in rows]}


def read_hwp_sections(source, parse):
    results = []
    remaining = MAX_SECTION_BYTES

    try:
        with OleFileIO(source) as compound:
            header = compound.openstream("FileHeader").read(40)

            if len(header) < 40 or not header.startswith(b"HWP Document File\x00"):
                return []

            flags, = struct.unpack_from("<I", header, 36)

            if flags & 0b110:
                return []

            streams = sorted(
                (int(name[7:]), name) for storage, name in
                (entry for entry in compound.listdir() if len(entry) == 2)
                if storage == "BodyText" and re.fullmatch(r"Section[0-9]+", name)
            )

            for _, name in streams:
                with compound.openstream(["BodyText", name]) as stream:
                    data = stream.read(MAX_SECTION_BYTES + 1)

                if flags & 1:
                    decoder = zlib.decompressobj(-15)
                    data = decoder.decompress(data, remaining + 1)

                    if not decoder.eof:
                        return []

                if len(data) > remaining:
                    return []

                remaining -= len(data)
                results.extend(parse(data))
    except (OSError, ValueError, struct.error, zlib.error):
        return []

    return results


def read_hwp_paragraphs(source):
    """암호화·배포용 파일을 제외하고 본문 문단을 읽습니다."""

    return read_hwp_sections(source, section_paragraphs)


def read_hwp_two_column_tables(source):
    tables = read_hwp_sections(source, section_two_column_tables)

    for table in tables:
        for row in table["rows"]:
            for cell in row["cells"]:
                cell["text"] = "\n".join(cell.pop("paragraphs"))

    return tables
