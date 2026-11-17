"""JSON을 원본 그대로 백업한 뒤 기존 필드를 보존하며 공통 형식으로 맞춥니다."""
import argparse
import hashlib
import json
import shutil
from datetime import datetime
from zoneinfo import ZoneInfo

from app.paths import DATA_DIR
from app.ocr.pipeline import save_json
from app.ocr.records import RecordNormalizer
from scripts.sirens.run import pipeline_lock


def assert_preserved(before, after):
    for key, value in before.items():
        if key == "수집정보" and isinstance(value, dict):
            if any(after[key].get(name) != item for name, item in value.items()):
                raise ValueError("기존 수집정보가 변경됐습니다.")
        elif key not in after or after[key] != value:
            raise ValueError(f"기존 필드가 변경됐습니다: {key}")


def migrate(*, apply=False):
    directory = DATA_DIR / "sirens"
    paths = [directory / "all_accidents.json", *sorted((directory / "structured").glob("*.json"))]
    originals = {path: path.read_bytes() for path in paths}
    documents = {path: json.loads(raw) for path, raw in originals.items()}
    records = [row for value in documents.values() for row in (value if isinstance(value, list) else [value])]
    normalizer = RecordNormalizer(records, data_dir=DATA_DIR)
    updated = {}
    added = {}

    for path, value in documents.items():
        rows = value if isinstance(value, list) else [value]
        results = []

        for row in rows:
            result = normalizer.normalize(row)
            assert_preserved(row, result)
            for key in result.keys() - row.keys():
                added[key] = added.get(key, 0) + 1
            if normalizer.normalize(result) != result:
                raise ValueError("두 번째 실행에서 JSON이 다시 바뀝니다.")
            results.append(result)

        updated[path] = results if isinstance(value, list) else results[0]

    result = {
        "applied": apply,
        "files": len(paths),
        "records": len(records),
        "changed_files": sum(documents[path] != updated[path] for path in paths),
        "added_fields": added,
        "original_fields_preserved": True,
        "repeat_is_identical": True,
    }

    if apply:
        stamp = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d_%H%M%S_%f")
        backup = directory / "json_backups" / stamp
        manifest = []

        # 모든 파일의 백업과 해시 확인을 끝낸 뒤에만 원본을 수정합니다.
        for path, raw in originals.items():
            relative = path.relative_to(directory)
            target = backup / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            if target.read_bytes() != raw:
                raise ValueError("JSON 백업 검증에 실패했습니다.")
            manifest.append({"path": str(relative), "sha256": hashlib.sha256(raw).hexdigest()})

        save_json(backup / "manifest.json", manifest)
        written = []

        try:
            for path in paths:
                if path.read_bytes() != originals[path]:
                    raise ValueError("작업 중 JSON이 변경됐습니다.")
                if documents[path] != updated[path]:
                    save_json(path, updated[path])
                    written.append(path)
                if json.loads(path.read_text(encoding="utf-8")) != updated[path]:
                    raise ValueError("JSON 저장 검증에 실패했습니다.")
        except Exception:
            for path in written:
                shutil.copy2(backup / path.relative_to(directory), path)
            raise

        result["backup"] = str(backup)
        save_json(backup / "result.json", result)

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="백업 후 실제 JSON을 변경합니다.")
    args = parser.parse_args()
    with pipeline_lock():
        migrate(apply=args.apply)


if __name__ == "__main__":
    main()
