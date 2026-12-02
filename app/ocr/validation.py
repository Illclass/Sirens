"""OCR 결과의 영역·날짜·본문 근거를 검증하고 최종 JSON 필드를 정리"""
import copy
import json
import re
import unicodedata
from copy import deepcopy
from datetime import date, datetime, time
from pathlib import Path
from statistics import median

from pydantic import BaseModel

from app.collectors.kosha.client import BOARD_URL
from app.paths import DATA_DIR


# 1. OCR 영역 정리와 날짜·시각 검증

VERSION = "kosha-portrait-v5-body-last-line"
WEEKDAYS = "월화수목금토일"
RELEASE = re.compile(r"배포일시\s*:\s*(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일\s*(\d{1,2}):(\d{2})")
ACCIDENT = re.compile(
    r"^['’‘]?(\d{2}|\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일"
    r"\s*\(([월화수목금토일])\)\s*(\d{1,2}):(\d{2})경"
)


def _ordered_rows(items):
    """같은 줄의 영역을 묶고 왼쪽부터 정렬"""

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
            # 재인식에서 빠진 작은 마침표는 기존 인식 결과로 보존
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
    """여러 크롭에서 날짜가 일치하는 실제 인식 결과만 사용"""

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
                    # 접두어가 누락되면 첫 줄 전체 재인식
                    rest = sections["body"].splitlines()[1:]
                    proposed["body"] = "\n".join([text, *rest])
                    rule = "date_crop_first_row"
                else:
                    # 좁은 크롭은 날짜 확인에만 사용하고 본문 교체에서 제외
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

        # 좁은 크롭과 넓은 크롭의 날짜가 일치할 때만 채택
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
    """원시 필드 보존과 영역별 텍스트·보정·날짜 검증 추가"""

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
        elif 430 <= y <= 645 and 90 <= x <= 920:
            # 네 줄짜리 사고경위의 마지막 줄까지 포함하고, 삽화 영역은 제외합니다.
            region = "body"
        elif 1135 <= y <= 1305 and 245 <= x <= 920:
            region = "prevention"

        if region is None:
            discarded.append(index)
            continue

        text = field.get("inferText", "").strip()
        # 본문 앞 세로선은 표 테두리 흔적으로 제거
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
    # 캐시된 검증 표시 대신 원시 필드로 재검증
    document = prepare_document(raw, info.get("width", 0), info.get("height", 0))["prepared"]

    if not document["validation"]["valid"]:
        raise ValueError("OCR 검수 필요: " + "; ".join(error["message"] for error in document["validation"]["errors"]))

    return document


# 2. 지역·기인물의 본문 근거 검증


PROVINCES = (
    "서울특별시|부산광역시|대구광역시|인천광역시|광주광역시|대전광역시|울산광역시|"
    "세종특별자치시|강원특별자치도|전북특별자치도|제주특별자치도|"
    "서울시|부산시|대구시|인천시|광주시|대전시|울산시|세종시|"
    "경기도|강원도|충청북도|충청남도|전라북도|전라남도|경상북도|경상남도|제주도|"
    "서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주"
)
REGION_PATTERN = re.compile(
    rf"(?:{PROVINCES})(?:(?:{PROVINCES}))?"
    r"(?:\s*[가-힣]{1,12}(?:시|군|구|읍|면|동)){0,3}"
)
ABBREVIATED_REGION_PATTERN = re.compile(rf"(?:{PROVINCES})(?:\s+[가-힣]{{1,12}}){{1,3}}")
LOCAL_REGION_PATTERN = re.compile(
    r"[가-힣]{1,12}(?:시|군|구)(?:\s+[가-힣]{1,12}(?:시|군|구|읍|면|동)){0,3}"
    r"|[가-힣]{1,12}(?:\s+[가-힣]{1,12}(?:시|군|구|읍|면|동)){1,3}"
)


class QuotedValue(BaseModel):
    value: str | None
    quote: str | None


class DescriptionFacts(BaseModel):
    region: QuotedValue
    cause_object: QuotedValue






def explicit_region(description):
    candidates = []

    for match in REGION_PATTERN.finditer(description):
        following = description[match.end():].lstrip()

        if following.startswith(("소재", "일대")):
            candidates.append(match.group().strip())

    unique = set(candidates)

    return unique.pop() if len(unique) == 1 else None


def grounded_value(description, value, quote, *, limit):
    if not isinstance(value, str) or not isinstance(quote, str):
        return None

    value, quote = value.strip(), quote.strip()

    # 근거와 값이 모두 원문 안에 있어야  문장 보정·유추는 하지 않음
    # 모델이 근거 바깥에 붙인 인용 부호만 제거하고 다시 원문 포함 여부를 검사
    if quote not in description:
        quote = quote.strip("\"'“”‘’")

    if not value or len(value) > limit or not quote or quote not in description:
        return None

    if value not in quote:
        return None

    return value


def validated_facts(description, facts):
    if isinstance(facts, dict):
        facts = DescriptionFacts.model_validate(facts)

    region = grounded_value(
        description, facts.region.value, facts.region.quote, limit=100,
    )
    cause_object = grounded_value(
        description, facts.cause_object.value, facts.cause_object.quote, limit=200,
    )

    # 지역은 명시된 행정구역만 사용 기계·장소 이름은 지역이 아닙니다
    if region and not REGION_PATTERN.fullmatch(region):
        abbreviated = ABBREVIATED_REGION_PATTERN.fullmatch(region) or LOCAL_REGION_PATTERN.fullmatch(region)
        explicit_location = re.search(re.escape(region) + r"\s*소재", description)
        background = {"공장", "현장", "건물", "옥상", "사업장", "작업장", "도로", "창고"}

        if not abbreviated or not explicit_location or background.intersection(region.split()):
            region = None

    # 모델이 놓친 명확한 지역 표기는 원문에서 보충
    return {"지역": region or explicit_region(description), "기인물": cause_object}


# 3. 최종 JSON 필드와 수집정보 정리

COLLECTION_FIELDS = (
    "post_id", "post_ids", "attachment_id", "source_filename",
    "sha256", "collected_at",
)


def normalized(value):
    return unicodedata.normalize("NFC", value or "")


class RecordNormalizer:
    def __init__(self, records=(), *, data_dir=DATA_DIR):
        self.directory = Path(data_dir) / "sirens"
        state_path = self.directory / "collection/state.json"
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
        self.collected = list(state.get("images", {}).values())
        self.records = list(records)
        self.paths = {}

        for folder in ("downloaded_cards",):
            self.paths[folder] = {
                normalized(path.stem): f"{folder}/{path.name}"
                for path in (self.directory / folder).glob("*")
                if path.is_file() and not path.is_symlink()
            }

    def matching(self, data):
        # UUID·URL을 우선하고 제목은 식별 정보가 서로 모순되지 않을 때만 사용
        matches = []

        for record in self.records:
            if any(
                data.get(key) and record.get(key) and data[key] != record[key]
                for key in ("id", "이미지링크")
            ):
                continue

            if any(data.get(key) and data[key] == record.get(key) for key in ("id", "이미지링크")) or (
                data.get("제목") and normalized(data["제목"]) == normalized(record.get("제목"))
            ):
                matches.append(record)

        return matches

    def normalize(self, record, *, collected=None):
        data = copy.deepcopy(record)
        data.pop("사고이미지", None)
        matches = self.matching(data)

        # 여러 근거가 서로 다르면 값을 추측하거나 기존 필드를 덮어쓰지 않음
        for key in ("id", "이미지링크", "지역", "기인물", "게시판링크", "원본이미지"):
            values = [row[key] for row in matches if row.get(key) is not None]

            if key not in data and values and all(value == values[0] for value in values):
                data[key] = copy.deepcopy(values[0])

        source = data.get("이미지링크")
        evidence = collected

        if evidence is None and source:
            rows = [row for row in self.collected if row.get("source_image_url") == source]
            evidence = rows[0] if len(rows) == 1 else None

        collection = data.setdefault("수집정보", {})

        if not isinstance(collection, dict):
            raise ValueError("수집정보는 JSON 객체여야 합니다.")

        for key in COLLECTION_FIELDS:
            values = [row.get("수집정보", {}).get(key) for row in matches]
            values = [value for value in values if value is not None]

            if evidence and evidence.get(key) is not None:
                values.append(evidence[key])

            if key not in collection and values and all(value == values[0] for value in values):
                collection[key] = copy.deepcopy(values[0])

        # 원본 주소와 실제 존재하는 파일만 경로 보충의 근거로 사용
        title = normalized(data.get("제목"))
        data.setdefault("게시판링크", BOARD_URL if source and source.startswith(
            "https://portal.kosha.or.kr/"
        ) else None)
        data.setdefault("원본이미지", self.paths["downloaded_cards"].get(title))
        data.setdefault("지역", None)
        data.setdefault("기인물", None)

        return data
