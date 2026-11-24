"""조사보고서의 조사 근거와 원인·권고 항목을 로컬 청크로 만든다."""
import re
from uuid import NAMESPACE_URL, uuid5


VERSION = "moel-investigation-v3"
SECTION_GROUPS = {"overview", "chronology", "evidence", "cause", "prevention", "policy_proposal"}
ITEM_MARKER = re.compile(
    r"^(?:(?P<bullet>[❍○◦●▪■□]|m\s)|(?P<letter>[가-하][.)])|"
    r"(?P<number>\(?\d+\))|(?P<circled>[①-⑳]))"
)
CAUSE_LEVEL = re.compile(r"^(?:\d+[.)]\s*)?(직접|간접)적?\s*원인$")


def _element_position(element):
    first = element["line_refs"][0]
    return first["page"], first["bbox"][1]


def _groups(section, limit):
    items = []
    scope = None
    item_style = None
    length = 0
    section_kind = section["kind"]

    for element in section["elements"]:
        text = element["text"]

        if section_kind == "cause" and CAUSE_LEVEL.fullmatch(text):
            if items:
                yield scope, items
                items = []

            length = 0
            scope = text
            item_style = None
            continue

        marker = ITEM_MARKER.match(text) if section_kind in {"cause", "prevention"} else None

        if marker and item_style is None:
            item_style = marker.lastgroup

        new_item = marker and marker.lastgroup == item_style

        if items and (new_item or (length >= limit and element["kind"] != "caption")):
            yield scope, items
            items = []
            length = 0

        items.append(element)
        length += len(text)

    if items:
        yield scope, items


def _caption_reference(element, visual_pages):
    line = element["line_refs"][0]
    ref = {"text": element["text"], "page": line["page"], "bbox": line["bbox"]}

    if re.match(r"^[【\[〈<（(]?\s*표", element["text"]):
        return ref

    x0, y0, x1, y1 = line["bbox"]
    nearby = []

    for image in visual_pages.get(line["page"], []):
        left, top, right, bottom = image["bbox"]
        horizontal_overlap = min(right, x1) - max(left, x0)

        if horizontal_overlap > 0 and min(abs(y0 - bottom), abs(top - y1)) <= 36:
            nearby.append(image["image_id"])

    if nearby:
        ref["nearby_image_ids"] = nearby

    return ref


def chunk_document(structured, *, max_chars=1100):
    if max_chars < 1:
        raise ValueError("청크 길이 기준은 1 이상이어야 합니다.")

    post = structured["post"]
    attachment = structured["attachment"]
    identity = (
        f'{post["source_url"]}/{attachment["file_id"]}/{attachment["sha256"]}/'
        f'{structured["version"]}/{VERSION}'
    )
    visual_pages = {entry["page"]: entry["images"] for entry in structured["visual_pages"]}
    chunks = []

    def add(section, heading, scope, evidence, *, captions=(), table=None):
        pages = [ref["page"] for element in evidence for ref in element["line_refs"]]

        if table is not None:
            pages = [table["page_number"]]
            rows = [" | ".join(cell["text"] or "" for cell in row["cells"]) for row in table["rows"]]
            body = "\n".join(rows)
        else:
            body = "\n".join(element["text"] for element in evidence)

        if not body.strip():
            return

        text = "\n".join(part for part in (post["title"], heading, scope, body) if part)
        chunk = {
            "chunk_id": str(uuid5(NAMESPACE_URL, f"{identity}/{len(chunks)}/{text}")),
            "kind": section["kind"] if table is None else "table",
            "section_kind": section["kind"],
            "heading": heading,
            "heading_ref": section["heading"],
            "heading_labels": section["heading_labels"],
            "subheading": scope,
            "page_start": min(pages),
            "page_end": max(pages),
            "labels": sorted(set(section["heading_labels"]).union(
                label for element in evidence for label in element["labels"]
            )),
            "chunk_text": text,
            "evidence": evidence,
        }

        if captions:
            chunk["captions"] = list(captions)

        if table is not None:
            chunk["table"] = table

        chunks.append(chunk)

    for section in structured["sections"]:
        if section["kind"] not in SECTION_GROUPS:
            continue

        heading = section["heading"]["text"]
        events = [
            (_element_position(items[0]), scope, items, None)
            for scope, items in _groups(section, max_chars)
        ]
        events.extend(
            ((table["page_number"], table["bbox"][1]), None, [], table)
            for table in section.get("tables", [])
        )

        for _, scope, items, table in sorted(events, key=lambda event: event[0]):
            captions = [
                _caption_reference(element, visual_pages)
                for element in items if element["kind"] == "caption"
            ]
            add(section, heading, scope, items, captions=captions, table=table)

    return {
        "version": VERSION,
        "structure_version": structured["version"],
        "post": post,
        "attachment": attachment,
        "page_count": structured["page_count"],
        "accident_date_check": structured["accident_date_check"],
        "warnings": structured["warnings"],
        "chunks": chunks,
    }
