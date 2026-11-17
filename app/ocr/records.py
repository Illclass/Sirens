"""기존 값을 보존하면서 사이렌 JSON의 공통 필드를 보충합니다."""
import copy
import json
import unicodedata
from pathlib import Path

from app.collectors.kosha_client import BOARD_URL
from app.paths import DATA_DIR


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

        for folder in ("downloaded_cards", "cropped_illustrations"):
            self.paths[folder] = {
                normalized(path.stem): f"{folder}/{path.name}"
                for path in (self.directory / folder).glob("*")
                if path.is_file() and not path.is_symlink()
            }

    def matching(self, data):
        # UUID·URL을 우선하고 제목은 식별 정보가 서로 모순되지 않을 때만 사용합니다.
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
        matches = self.matching(data)

        # 여러 근거가 서로 다르면 값을 추측하거나 기존 필드를 덮어쓰지 않습니다.
        for key in ("id", "이미지링크", "지역", "기인물", "게시판링크", "원본이미지", "사고이미지"):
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

        # 원본 주소와 실제 존재하는 파일만 경로 보충의 근거로 사용합니다.
        title = normalized(data.get("제목"))
        data.setdefault("게시판링크", BOARD_URL if source and source.startswith(
            "https://portal.kosha.or.kr/"
        ) else None)
        data.setdefault("원본이미지", self.paths["downloaded_cards"].get(title))
        data.setdefault("사고이미지", self.paths["cropped_illustrations"].get(title + "_사고"))
        data.setdefault("지역", None)
        data.setdefault("기인물", None)
        return data
