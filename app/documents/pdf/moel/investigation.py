"""조사보고서의 본문 구획과 PDF 근거 위치를 구조화한다."""
import re
from datetime import date

from app.documents.pdf.extract import extract_page, open_pdf
from app.documents.pdf.tables import read_table_cells


VERSION = "moel-investigation-v3"
TOP_HEADINGS = (
    (r"(?:재해발생)?사업장개요", "workplace"),
    (r"(?:재해자|피재자)인적사항", "personal"),
    (r"(?:재해|사고)(?:발생)?(?:경위|개요)", "overview"),
    (r"(?:재해|사고)?조사내용", "evidence"),
    (r"(?:재해)?조사자(?:의견|소견)", "opinion"),
)
CAUSE = re.compile(r"(?:(?:재해|사고)발생|재해|사고)?원인(?:분석)?$")
PREVENTION = re.compile(
    r"(?:(?:동종)?재해)?(?:재발방지|예방)대책$|안전조치권고$"
)
CHRONOLOGY = re.compile(r"(?:재해|사고)(?:발생)?(?:의)?(?:경위|과정)(?:\(.*\))?$")
CAPTION = re.compile(
    r"^(?:[【\[〈<（(]\s*)?(?:사진|그림|도면|표)\s*\d+(?:[.-]\d+)*\s*(?:[】\]〉>）).:]|\s)"
)
BULLET = re.compile(
    r"^(?:[❍○◦●▪■□◇▶▷※·•–­]|m |[-–]\s*[^\d]|\(?\d+\)|[가-하][.)]|[①-⑳])"
)
DATE_PATTERN = re.compile(
    r"(?<!\d)(20\d\d|[‘’'′]\s*\d{2})\s*(?:년|[.\-/])\s*"
    r"(\d{1,2})\s*(?:월|[.\-/])\s*(\d{1,2})(?!\d)"
)


def _heading(text, current):
    compact = re.sub(r"\s+", "", text)
    major = re.match(r"^([1-5])[.]([^\d].*)$", compact)

    if major:
        number = int(major[1])
        pattern, kind = TOP_HEADINGS[number - 1]
        if number > current and re.match(pattern, major[2]):
            return number, kind

    if current < 4:
        return None

    subdivision = re.match(rf"^{current}-\d+[.](.+)$", compact)
    label = subdivision or re.match(r"^(?:[가-하][.)]|\(?\d+\)|[■□❍○])(.+)$", compact)
    if not label:
        if current == 5 and re.fullmatch(r"제도개선대책(?:\(안\))?", compact):
            return current, "policy_proposal"
        return None
    value = label[1].rstrip(".:")

    if current == 5:
        if CAUSE.fullmatch(value):
            return current, "cause"
        if PREVENTION.fullmatch(value):
            return current, "prevention"
        if re.fullmatch(r"(?:작업(?:장|현장)(?:의)?)?위험요인", value):
            return current, "evidence"
    elif current == 4:
        if CHRONOLOGY.fullmatch(value):
            return current, "chronology"
        if (
            subdivision
            or re.match(r"^[가-하][.]", compact)
            or re.fullmatch(r".{0,45}원인추정|결론", value)
        ):
            return current, "evidence"
    return None


def _assessment(text):
    compact = re.sub(r"\s+", "", text)
    markers = {
        "uncertain": (
            r"확인(?:이|할수)?(?:불가|곤란|없)|알수없|기억하지못|미확인|특정할수없"
        ),
        "inferred": (
            r"추정|사료|개연성|가능성|것으로(?:보임|보여|판단|파악|생각)|가정하면"
        ),
        "cctv": r"(?i:CCTV)|영상(?:을|에서|으로)",
        "statement": r"진술|면담|인터뷰|증언",
        "inspection": r"현장(?:조사|확인)|실측|측정|시험결과",
        "record": r"작업지시서|작업일지|기록(?:에|을|에서)",
    }

    return [name for name, pattern in markers.items() if re.search(pattern, compact)]


def _separate_blocks(previous, current):
    if previous["page"] != current["page"] or previous["block"] == current["block"]:
        return False
    px, top, _, bottom = previous["bbox"]
    x, y, _, _ = current["bbox"]
    return y <= top + 1 or y - bottom > max(10, bottom - top) or abs(x - px) > 30


def _sections(pages, tables):
    sections = []
    section = None
    paragraph = []
    major = 0

    def flush(kind="paragraph"):
        if not paragraph:
            return
        text = " ".join(line["text"] for line in paragraph)
        section["elements"].append({
            "kind": kind,
            "text": text,
            "line_refs": paragraph.copy(),
            "labels": _assessment(text),
        })
        paragraph.clear()

    for page in pages:
        number = page["page_number"]
        page_tables = tables.get(number, [])
        contained = set()

        for table in page_tables:
            left, top, right, bottom = table["bbox"]
            for block in page["blocks"]:
                for i, line in enumerate(block["lines"]):
                    x0, y0, x1, y1 = line["bbox"]
                    if left - 1 <= x0 <= x1 <= right + 1 and top - 1 <= y0 <= y1 <= bottom + 1:
                        contained.add((block["block_id"], i))

        lines = [
            {
                "page": number,
                "block": block["block_id"],
                "line": i,
                "bbox": line["bbox"],
                "text": line["text"].strip(),
            }
            for block in page["blocks"]
            for i, line in enumerate(block["lines"])
        ]
        section_positions = []
        if section:
            section_positions.append((0, section))
        for line in lines:
            text = line["text"]
            if not text or re.fullmatch(r"-\s*\d+\s*-", text):
                continue
            boundary = _heading(text, major)
            if boundary:
                flush()
                major, kind = boundary
                section = {
                    "kind": kind,
                    "heading": line,
                    "heading_labels": _assessment(text),
                    "elements": [],
                }
                sections.append(section)
                section_positions.append((line["bbox"][1], section))
                continue
            if section is None or (line["block"], line["line"]) in contained:
                continue
            if CAPTION.match(text):
                flush()
                paragraph.append(line)
                flush("caption")
                continue
            if BULLET.match(text) or (paragraph and _separate_blocks(paragraph[-1], line)):
                flush()
            paragraph.append(line)

        for table in page_tables:
            candidates = [(y, owner) for y, owner in section_positions if y <= table["bbox"][1] + 1]
            if candidates:
                _, owner = max(candidates, key=lambda item: item[0])
                owner.setdefault("tables", []).append(table)
    flush()
    return sections


def _table_grids(page):
    # Find line-bounded grids on this report type; ignore decorative single-cell boxes.
    detected = page.find_tables(strategy="lines_strict")
    return [table for table in read_table_cells(page, detected)
            if table["row_count"] >= 2 and table["col_count"] >= 2
            and sum(any(cell["text"] for cell in row["cells"]) for row in table["rows"]) >= 2]


def _date_evidence(sections, board_date):
    for section in sections:
        if section["kind"] != "overview":
            continue
        for element in section["elements"]:
            match = DATE_PATTERN.search(element["text"])
            if match is None:
                continue
            parts = [int(re.sub(r"\D", "", part)) for part in match.groups()]
            if parts[0] < 100:
                parts[0] += 2000
            try:
                value = date(*parts).isoformat()
            except ValueError:
                continue
            return {
                "board_date": board_date,
                "pdf_date": value,
                "status": "match" if board_date == value else "mismatch",
                "line_refs": element["line_refs"],
            }
    return {"board_date": board_date, "pdf_date": None, "status": "missing", "line_refs": []}


def _case_evidence(sections):
    # 원문에서 찾은 설비·작업 단계 후보를 근거와 함께 보존한다.
    equipment = re.compile(r"기인물|(?:재해|사고)발생설비")
    task = re.compile(r"(?:재해|사고)발생(?:관련)?(?:작업|공정|공종)")
    headings = [(section["heading"], re.sub(r"\s+", "", section["heading"]["text"])) for section in sections]

    return {
        "equipment_headings": [heading for heading, text in headings if equipment.search(text)],
        "task_headings": [heading for heading, text in headings if task.search(text)],
        "mechanism_passages": [
            element
            for section in sections if section["kind"] == "overview"
            for element in section["elements"] if element["kind"] == "paragraph"
        ],
    }


def structure_pdf(path, post):
    with open_pdf(path) as pdf:
        pages = [extract_page(page) for page in pdf]
        tables = {page.number + 1: _table_grids(page) for page in pdf if page.number >= 2}

    sections = _sections(pages, tables)
    pdf_date = _date_evidence(sections, post["accident_date"])
    visible = {"overview", "chronology", "evidence", "cause", "prevention", "opinion", "policy_proposal"}
    sections = [section for section in sections if section["kind"] in visible]
    present = {
        section["kind"] for section in sections
        if section.get("tables") or any(e["kind"] == "paragraph" for e in section["elements"])
    }
    warnings = [
        f"missing_{kind}"
        for kind in ("overview", "chronology", "cause", "prevention")
        if kind not in present
    ]

    if not any(page["blocks"] for page in pages):
        warnings.append("no_extractable_text")
    if pdf_date["status"] != "match":
        warnings.append(f"accident_date_{pdf_date['status']}")
    return {
        "version": VERSION,
        "page_count": len(pages),
        "accident_date_check": pdf_date,
        "warnings": warnings,
        "sections": sections,
        "case_evidence": _case_evidence(sections),
        "visual_pages": [{"page": p["page_number"], "images": p["images"]} for p in pages if p["images"]],
    }
