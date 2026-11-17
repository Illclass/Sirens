"""Prepare the portrait KOSHA card template without guessing unreadable words."""
import re
from copy import deepcopy
from datetime import date, datetime, time
from statistics import median

VERSION = "kosha-portrait-v4-weekday-warning"
WEEKDAYS = "월화수목금토일"
RELEASE = re.compile(r"배포일시\s*:\s*(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일\s*(\d{1,2}):(\d{2})")
ACCIDENT = re.compile(
    r"^['’‘]?(\d{2}|\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일"
    r"\s*\(([월화수목금토일])\)\s*(\d{1,2}):(\d{2})경"
)


def _ordered_rows(items):
    """Group boxes by baseline before sorting fragments from left to right."""
    if not items:
        return []
    tolerance = median(item["height"] for item in items) * 0.45
    rows = []
    for item in sorted(items, key=lambda item: (item["y"], item["x"])):
        if not rows or abs(item["y"] - median(i["y"] for i in rows[-1])) > tolerance:
            rows.append([item])
        else:
            rows[-1].append(item)
    return [sorted(row, key=lambda item: item["x"]) for row in rows]


def _ordered_text(items):
    return "\n".join(" ".join(item["text"] for item in row) for row in _ordered_rows(items))


def apply_line_recovery(sections, attempts):
    sections = dict(sections)
    edits = []
    for attempt in attempts:
        region, index = attempt.get("region"), attempt.get("row")
        if region not in {"body", "prevention"} or not isinstance(index, int):
            continue
        rows = sections[region].splitlines()
        if index < 0 or index >= len(rows):
            continue
        groups = {}
        for candidate in attempt.get("candidates", []):
            if candidate.get("confidence", 0) >= 0.9:
                key = "".join(candidate.get("text", "").split())
                if key:
                    groups.setdefault(key, []).append(candidate)
        supported = [group for group in groups.values() if len({c.get("scale") for c in group}) >= 2]
        if len(supported) != 1:
            continue
        best = max(supported[0], key=lambda candidate: candidate["confidence"])
        if best["confidence"] < attempt.get("original_confidence", 1) - 0.01:
            continue
        before, after = rows[index], best["text"].strip()
        ending = re.search(r"[.!?]+$", before)
        if ending and not re.search(r"[.!?]+$", after):
            # A reread may drop a tiny full stop. Retain punctuation already read.
            after += ending.group(0)
        if "".join(before.split()) != "".join(after.split()):
            rows[index] = after
            sections[region] = "\n".join(rows)
            edits.append({"region": region, "row": index, "rule": "line_crop_consensus",
                          "before": before, "after": after, "crop_box": attempt["crop_box"],
                          "confidence": best["confidence"]})
    return sections, edits


def validate_datetimes(sections):
    errors = []
    dates = {}
    release_match = RELEASE.fullmatch(" ".join(sections["release"].split()))
    accident_match = ACCIDENT.match(" ".join(sections["body"].split()))
    release_date = accident_date = release_time = accident_time = None
    if release_match:
        try:
            year, month, day, hour, minute = map(int, release_match.groups())
            release_date = date(year, month, day)
            release_time = time(hour, minute)
            dates.update(배포날짜=release_date.isoformat(), 배포시간=release_time.strftime("%H:%M"))
        except ValueError:
            errors.append({"code": "release_datetime_value", "message": "배포일시의 달력 날짜 또는 시각이 유효하지 않습니다."})
    else:
        errors.append({"code": "release_datetime_syntax", "message": "배포일시 표기를 확실하게 판독할 수 없습니다."})
    if accident_match:
        try:
            year, month, day, weekday, hour, minute = accident_match.groups()
            year = int(year) + (2000 if len(year) == 2 else 0)
            accident_date = date(year, int(month), int(day))
            accident_time = time(int(hour), int(minute))
            dates.update(사고날짜=accident_date.isoformat(), 사고시간=accident_time.strftime("%H:%M"))
        except ValueError:
            errors.append({"code": "accident_datetime_value", "message": "사고일시의 달력 날짜 또는 시각이 유효하지 않습니다."})
    else:
        errors.append({"code": "accident_datetime_syntax", "message": "사고일시 표기가 손상되었거나 누락되었습니다. 원본 검수가 필요합니다."})
    if accident_date and release_date and accident_time and release_time:
        if datetime.combine(accident_date, accident_time) > datetime.combine(release_date, release_time):
            errors.append({"code": "accident_after_release", "message": "사고 일시가 배포 일시보다 늦습니다."})
    return dates, errors


def datetime_warnings(sections, dates):
    match = ACCIDENT.match(" ".join(sections["body"].split()))
    if not match or "사고날짜" not in dates:
        return []
    source_weekday = match.group(4)
    calendar_weekday = WEEKDAYS[date.fromisoformat(dates["사고날짜"]).weekday()]
    if source_weekday == calendar_weekday:
        return []
    return [{"code": "accident_weekday_mismatch",
             "message": "원문 요일과 달력 요일이 다릅니다. 원문 표기를 보존하고 처리를 계속합니다.",
             "date": dates["사고날짜"], "source_weekday": source_weekday,
             "calendar_weekday": calendar_weekday}]


def apply_date_recovery(sections, attempts):
    """Only use actual crop readings whose parsed dates agree across variants."""
    sections = dict(sections)
    edits, errors = [], []
    for attempt in attempts:
        region = attempt.get("region")
        if region not in {"accident", "release"}:
            continue
        candidates = []
        for reading in attempt.get("candidates", []):
            if reading.get("confidence", 0) < 0.9:
                continue
            text = " ".join(reading.get("text", "").split())
            proposed = dict(sections)
            if region == "accident":
                if not sections["body"]:
                    continue
                match = ACCIDENT.match(text)
                if not match:
                    continue
                prefix = match.group(0)
                old = " ".join(sections["body"].split())
                old_prefix = re.match(r"^['’‘]?\d{2,4}년.*?\d{1,2}:\d{2}\s*경", old)
                if old_prefix:
                    proposed["body"] = prefix + " " + old[old_prefix.end():].lstrip()
                    rule = "date_crop_prefix"
                elif reading.get("view") == "wide":
                    # If the prefix was missed altogether, reread the whole first row.
                    rest = sections["body"].splitlines()[1:]
                    proposed["body"] = "\n".join([text, *rest])
                    rule = "date_crop_first_row"
                else:
                    # A narrow view can confirm the date but cannot replace prose.
                    proposed["body"] = prefix + " " + old
                    rule = "date_crop_vote_only"
            else:
                match = re.search(r"\d{4}년\s*\d{1,2}월\s*\d{1,2}일\s*\d{1,2}:\d{2}", text)
                if not match:
                    continue
                proposed["release"] = "배포일시: " + match.group(0)
                rule = "date_crop_release"
            dates, problems = validate_datetimes(proposed)
            if any(p["code"].startswith(region + "_") for p in problems):
                continue
            keys = ("사고날짜", "사고시간") if region == "accident" else ("배포날짜", "배포시간")
            if not all(key in dates for key in keys):
                continue
            candidates.append((tuple(dates[key] for key in keys), reading, proposed, rule))
        signatures = {candidate[0] for candidate in candidates}
        if len(signatures) > 1:
            errors.append({"code": "date_recovery_conflict", "message": "날짜 크롭 재인식 후보가 서로 다릅니다."})
            continue
        # Require both a narrow and wide view to agree, not just one plausible guess.
        if len(signatures) != 1 or {candidate[1].get("view") for candidate in candidates} != {"narrow", "wide"}:
            continue
        usable = [candidate for candidate in candidates if candidate[3] != "date_crop_vote_only"]
        if not usable:
            continue
        _, reading, proposed, rule = max(usable, key=lambda candidate: candidate[1]["confidence"])
        key = "body" if region == "accident" else "release"
        edits.append({"region": region, "rule": rule, "before": sections[key], "after": proposed[key],
                      "crop_box": reading["crop_box"], "confidence": reading["confidence"]})
        sections = proposed
    return sections, edits, errors


def prepare_document(raw: dict, width: int, height: int) -> dict:
    """Retain raw fields; add region text, explicit edits and date validation."""
    output = deepcopy(raw)
    sections = {name: [] for name in ("release", "industry", "accident_type", "body", "prevention")}
    edits, discarded, errors = [], [], []
    if width <= 0 or height <= 0 or abs(width / height - 992 / 1403) > 0.03:
        errors.append({"code": "unsupported_layout", "message": "지원하는 세로형 사이렌 카드 비율이 아닙니다."})
    images = raw.get("images", [])
    if len(images) != 1 or images[0].get("inferResult") != "SUCCESS":
        errors.append({"code": "invalid_image_result", "message": "성공한 단일 이미지 결과가 필요합니다."})
    fields = images[0].get("fields", []) if len(images) == 1 else []
    for index, field in enumerate(fields):
        vertices = field.get("boundingPoly", {}).get("vertices", [])
        if not vertices or width <= 0 or height <= 0:
            errors.append({"code": "missing_geometry", "message": f"필드 {index}의 좌표 또는 이미지 크기가 없습니다."})
            continue
        x = sum(v["x"] for v in vertices) / len(vertices) * 992 / width
        y = sum(v["y"] for v in vertices) / len(vertices) * 1403 / height
        region = None
        if 180 <= y <= 220:
            region = "release"
        elif 305 <= y <= 345 and 350 <= x < 560:
            region = "industry"
        elif 305 <= y <= 345 and 560 <= x <= 790:
            region = "accident_type"
        elif 430 <= y <= 610 and 90 <= x <= 920:
            region = "body"
        elif 1135 <= y <= 1305 and 245 <= x <= 920:
            region = "prevention"
        if region is None:
            discarded.append(index)
            continue
        text = field.get("inferText", "").strip()
        # A leading pipe is a border artefact in prose, not an inferred word.
        cleaned = re.sub(r"^\|\s*(?=[가-힣])", "", text) if region in {"body", "prevention"} else text
        if cleaned != text:
            edits.append({"field": index, "rule": "leading_border_pipe", "before": text, "after": cleaned})
        sections[region].append({"x": x, "y": y, "height": max(1, (max(v["y"] for v in vertices) - min(v["y"] for v in vertices)) * 1403 / height), "text": cleaned,
                                 "confidence": field.get("inferConfidence", 0),
                                 "bounds": [min(v["x"] for v in vertices), min(v["y"] for v in vertices), max(v["x"] for v in vertices), max(v["y"] for v in vertices)]})
    line_boxes = {}
    for key in ("body", "prevention"):
        line_boxes[key] = []
        for row in _ordered_rows(sections[key]):
            weight = sum(max(1, len(item["text"])) for item in row)
            line_boxes[key].append({
                "bounds": [min(i["bounds"][0] for i in row), min(i["bounds"][1] for i in row), max(i["bounds"][2] for i in row), max(i["bounds"][3] for i in row)],
                "confidence": sum(item["confidence"] * max(1, len(item["text"])) for item in row) / weight,
            })
    sections = {key: _ordered_text(items) for key, items in sections.items()}
    before = sections["release"]
    sections["release"] = re.sub(r"(?<=배포일시)\s*[:：](?:\s*[:：])+", ":", before)
    if before != sections["release"]:
        edits.append({"region": "release", "rule": "duplicate_label_colon", "before": before, "after": sections["release"]})
    sections, line_edits = apply_line_recovery(sections, raw.get("line_recovery", []))
    edits.extend(line_edits)
    sections, recovery_edits, recovery_errors = apply_date_recovery(sections, raw.get("date_recovery", []))
    edits.extend(recovery_edits)
    errors.extend(recovery_errors)
    dates, date_errors = validate_datetimes(sections)
    errors.extend(date_errors)
    for key, value in sections.items():
        if not value.strip():
            errors.append({"code": "missing_region", "message": f"{key} 영역의 텍스트가 없습니다."})
    titles = {"release": "배포정보", "industry": "업종", "accident_type": "재해유형", "body": "사고경위", "prevention": "예방대책"}
    output["prepared"] = {
        "version": VERSION,
        "image_size": {"width": width, "height": height},
        "sections": sections,
        "line_boxes": line_boxes,
        "text": "\n\n".join(f"[{titles[key]}]\n{value}" for key, value in sections.items()),
        "dates": dates,
        "edits": edits,
        "excluded_field_indices": discarded,
        "validation": {"valid": not errors, "errors": errors},
        "warnings": datetime_warnings(sections, dates) +
                    ([{"code": "line_recovery_failed", "message": raw["line_recovery_error"]}]
                     if raw.get("line_recovery_error") else []),
    }
    return output


def validated_document(raw: dict) -> dict:
    from app.ocr.local import ENGINE

    if raw.get("engine") != ENGINE:
        raise ValueError("로컬 OCR 결과가 아닙니다.")
    if len(raw.get("images", [])) != 1:
        raise ValueError("성공한 단일 이미지 결과가 필요합니다.")
    info = raw["images"][0].get("convertedImageInfo", {})
    # Recompute from original fields; never trust cached validation flags.
    document = prepare_document(raw, info.get("width", 0), info.get("height", 0))["prepared"]
    if not document["validation"]["valid"]:
        raise ValueError("OCR 검수 필요: " + "; ".join(error["message"] for error in document["validation"]["errors"]))
    return document
