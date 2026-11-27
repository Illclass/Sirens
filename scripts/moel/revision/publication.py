"""공포 게시물 첨부의 신·구조문 추출"""
import json
import re
from datetime import date
from itertools import combinations

import pymupdf

from app.collectors.moel.law_board import attachment_format, attachment_path, read_file, verify_attachment
from app.documents.chunkers.legal import comparison_columns, iter_tables
from app.documents.hwp_text import read_hwp_two_column_tables
from app.documents.hwpx import extract_hwpx
from scripts.moel.revision.summary import major_changes


AMENDMENT = re.compile(r"\s*(일부개정|전부개정|제정|폐지)(?:법률|령|안)?(?:\s*공포)?\s*$")
PUBLICATION_NUMBER = re.compile(r"(고용노동부령|대통령령|법률)\s*제\s*(\d+)\s*호")
PUBLICATION_HEADING = re.compile(
    r"(?:^|\[|공포\s*번호\s*[:：]?)\s*(고용노동부령|대통령령|법률)\s*제\s*(\d+)\s*호",
    re.MULTILINE,
)
DATE_COMPONENTS = r"(\d{4})[.년-]\s*(\d{1,2})[.월-]\s*(\d{1,2})"
VERSION_PUBLICATION_DATE = re.compile(rf"\s*,\s*{DATE_COMPONENTS}[.일]?\s*(?=[,\]])")
ANNEX_LABEL = re.compile(r"\[별표\d+(?:의\d+)?\]")


def parse_date(match):
    if not match:
        return None

    try:
        return date(*(int(value) for value in match.groups()))
    except ValueError:
        return None


def date_from_body(body, label):
    match = re.search(
        rf"(?:^|\[)\s*{label}(?:일(?:은)?)?\s*[:：\]]?\s*{DATE_COMPONENTS}",
        body, re.MULTILINE,
    )
    return parse_date(match)


def row_values(row):
    return {
        cell["column_index"]: (cell.get("text") or "").strip()
        for cell in row["cells"]
        if not cell.get("covered_by") and cell.get("col_span", 1) == cell.get("row_span", 1) == 1
    }


def comparison_pairs(document):
    units = document["pages"] if document["source_format"] == "pdf" else document["sections"]

    for unit in units:
        for element in unit["elements"]:
            if element["type"] != "table":
                continue

            for table in iter_tables(element):
                columns = comparison_columns(table)

                if columns is None or len(table["rows"][0]["cells"]) != 2:
                    continue

                for row in table["rows"][1:]:
                    cells = row_values(row)
                    before, after = (cells.get(column, "") for column in columns)

                    if before and after and "".join(before.split()) != "".join(after.split()):
                        yield before, after


def annex_comparison_pairs(document):
    """신·구정원대비표에서 별표 번호와 직급별 전후 값을 함께 보존합니다."""

    in_comparison = False
    annex = ""

    for unit in document["sections"]:
        for element in unit["elements"]:
            if element["type"] in {"paragraph", "heading_candidate"}:
                original = element.get("text", "").strip()
                label = re.sub(r"[\s·ㆍ․]", "", original)

                if label == "신구정원대비표":
                    in_comparison = True
                    annex = ""
                elif in_comparison and ANNEX_LABEL.fullmatch(label):
                    annex = original
                elif label in {"부칙", "신구조문대비표"}:
                    in_comparison = False

            if not annex or not in_comparison or element["type"] != "table" or not element["rows"]:
                continue

            rows = element["rows"]
            headers = {column: "".join(value.split()) for column, value in row_values(rows[0]).items()}

            if headers != {0: "직급별", 1: "현행", 2: "개정안", 3: "증감"}:
                continue

            before, after = [annex], [annex]

            for row in rows[1:]:
                cells = row_values(row)
                grade, old, new = (cells.get(column, "") for column in (0, 1, 2))

                if grade and re.fullmatch(r"[\d,]+", old) and re.fullmatch(r"[\d,]+", new) and old != new:
                    before.append(f"{grade}: {old}")
                    after.append(f"{grade}: {new}")

            if len(before) > 1:
                yield "\n".join(before), "\n".join(after)

            annex = ""


def ruled_columns(page):
    """PDF의 세 세로선이 같은 높이로 이어지는 두 열의 경계를 찾습니다."""

    edges = sorted({
        (round(rect.x0, 1), round(rect.y0, 1), round(rect.y1, 1))
        for path in page.get_drawings()
        if path["type"] == "s" and (rect := path["rect"]).width < 0.5 and rect.height >= 20
    })

    for left, middle, right in combinations(edges, 3):
        if (middle[0] - left[0] >= page.rect.width / 5
                and right[0] - middle[0] >= page.rect.width / 5
                and max(left[1], middle[1], right[1]) - min(left[1], middle[1], right[1]) <= 2
                and max(left[2], middle[2], right[2]) - min(left[2], middle[2], right[2]) <= 2):
            yield (left[0], middle[0], right[0]), max(left[1], middle[1], right[1]), min(left[2], middle[2], right[2])


def pdf_comparison_pairs(source, document):
    """명시된 대비표 제목과 열 표제에 맞는 PDF 격자에서 좌우 원문을 읽습니다."""

    def label(element):
        return re.sub(r"[\sㆍ·․]", "", element.get("text") or "")

    starts = {}

    for unit in document["pages"]:
        elements = unit["elements"]

        for title, header in zip(elements, elements[1:]):
            if label(title) == "신구조문대비표" and label(header) in {"현행개정안", "개정전개정후"}:
                starts[unit["page_number"]] = header["bbox"]

    if not starts:
        return

    with pymupdf.open(source) as pdf:
        for page_number, header in starts.items():
            page = pdf[page_number - 1]
            bounds = [
                (xs, bottom) for xs, top, bottom in ruled_columns(page)
                if top <= header[1] and header[3] < bottom
                and xs[0] <= header[0] < xs[1] < header[2] <= xs[2]
            ]

            if len(bounds) != 1:
                continue

            xs, bottom = bounds[0]
            before, after = [], []
            top = header[3]

            for page_index in range(page_number - 1, len(pdf)):
                page = pdf[page_index]

                if page_index >= page_number:
                    continuations = [
                        (y0, y1) for columns, y0, y1 in ruled_columns(page)
                        if columns == xs and y0 <= page.rect.height / 5
                    ]

                    if len(continuations) != 1 or page_index + 1 in starts:
                        break

                    top, bottom = continuations[0]

                for parts, left, right in ((before, xs[0], xs[1]), (after, xs[1], xs[2])):
                    text = page.get_text(clip=(left, top, right, bottom), sort=True).strip()

                    if text:
                        parts.append(text)

                if bottom < page.rect.height * 0.85:
                    break

            if before and after:
                yield "\n".join(before), "\n".join(after)


def publication_details(root, post, body):
    """대비표를 우선하고 없으면 원문에 명시된 개정 요지를 사용합니다."""

    pairs = {}
    pdf_sources = []
    hwpx_documents = []

    def add_pairs(comparisons):
        for before, after in comparisons:
            pairs.setdefault(("".join(before.split()), "".join(after.split())), (before, after))

    for attachment in post["attachments"]:
        path = root / "structured" / post["post_id"] / f"{attachment['file_id']}.json"

        if path.is_file():
            document = json.loads(read_file(path))

            if (document["external_id"] != post["post_id"]
                    or document["attachment_file_id"] != attachment["file_id"]
                    or document["source_sha256"] != attachment["sha256"]
                    or document["attachment_source_url"] != attachment["source_url"]):
                raise ValueError("제·개정 첨부 구조화 파일의 출처가 수집 원본과 다릅니다.")
        else:
            source = attachment_path(root, post["post_id"], attachment, board="revision")

            if not source.is_file():
                continue

            suffix = attachment_format(source, attachment["filename"])

            if suffix not in {".hwp", ".hwpx"}:
                continue

            verify_attachment(source, attachment["sha256"])

            if suffix == ".hwpx":
                # DB 재사용으로 구조화 파일이 없는 경우에도 원본에서 대비표를 확인합니다.
                try:
                    document = {**extract_hwpx(source), "source_format": "hwpx"}
                except ValueError:
                    continue

                if document["source_sha256"] != attachment["sha256"]:
                    raise ValueError("제·개정 HWPX 원본이 추출 중 변경되었습니다.")
            else:
                document = {"source_format": "hwp", "sections": [{"elements": read_hwp_two_column_tables(source)}]}

        add_pairs(comparison_pairs(document))

        if document["source_format"] == "pdf":
            pdf_sources.append((attachment, document))
        elif document["source_format"] == "hwpx":
            hwpx_documents.append(document)

    # 구조화 표에서 대비 조문을 찾지 못하면 원본 PDF의 좌우 열을 확인합니다.
    if not pairs:
        for attachment, document in pdf_sources:
            source = attachment_path(root, post["post_id"], attachment, board="revision")
            verify_attachment(source, attachment["sha256"])

            add_pairs(pdf_comparison_pairs(source, document))

    if not pairs:
        for document in hwpx_documents:
            add_pairs(annex_comparison_pairs(document))

    body = body or ""
    title = post["title"].strip()
    amendment = AMENDMENT.search(title)
    number = PUBLICATION_HEADING.search(body)

    if number is None and pairs:
        number = PUBLICATION_NUMBER.search(body)

    promulgated = date_from_body(body, "공포")

    if promulgated is None and number and number[0].startswith("["):
        promulgated = parse_date(VERSION_PUBLICATION_DATE.match(body, number.end()))

    target_name = title[:amendment.start()].strip(" 「」") if amendment else title
    before_text = after_text = summary = None

    if pairs:
        before, after = zip(*pairs.values())
        before_text, after_text = "\n\n".join(before), "\n\n".join(after)
    else:
        summary = major_changes(root, post, body, target_name)

        if not summary:
            return None

    return {
        "target_name": target_name,
        "legal_type": post.get("law_type"),
        "publication_number": f"{number[1]} 제{number[2]}호" if number else None,
        "promulgation_date": promulgated,
        "effective_date": date_from_body(body, "시행"),
        "amendment_type": amendment[1] if amendment else None,
        "major_changes": summary,
        "before_text": before_text,
        "after_text": after_text,
    }
