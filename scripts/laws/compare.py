
import json
from pathlib import Path


def compare_laws(old_path: Path, new_path: Path):
    with open(old_path, encoding="utf-8") as f:
        old_chunks = json.load(f)

    with open(new_path, encoding="utf-8") as f:
        new_chunks = json.load(f)

    if not old_chunks or not new_chunks:
        raise ValueError("비교할 법령 데이터가 비어 있습니다.")

    old_law_id = {item["law_id"] for item in old_chunks}
    new_law_id = {item["law_id"] for item in new_chunks}

    if len(old_law_id) != 1 or old_law_id != new_law_id:
        raise ValueError("동일한 법령의 버전만 비교할 수 있습니다.")

    old = {item["article_number"]: item for item in old_chunks}
    new = {item["article_number"]: item for item in new_chunks}

    old_versions = {(item["law_mst"], item.get("effective_date")) for item in old_chunks}
    new_versions = {(item["law_mst"], item.get("effective_date")) for item in new_chunks}

    if len(old_versions) != 1 or len(new_versions) != 1:
        raise ValueError("파일에는 하나의 시행본만 포함되어야 합니다.")

    if old_versions == new_versions:
        print("동일한 시행본입니다. 비교를 건너뜁니다.")

        return []

    changes = []

    for number in sorted(old.keys() | new.keys()):
        before = old.get(number)
        after = new.get(number)

        if before is None:
            change_type = "added"
        elif after is None:
            change_type = "deleted"
        elif (
            before["article_title"] != after["article_title"]
            or before["content"] != after["content"]
        ):
            change_type = "modified"
        else:
            continue

        changes.append({
            "article_number": number,
            "change_type": change_type,
            "old_mst": before["law_mst"] if before else None,
            "new_mst": after["law_mst"] if after else None,
            "before": before,
            "after": after,
        })

    return changes

def save_changes(old_path: Path, new_path: Path, output_path: Path):
    changes = compare_laws(old_path, new_path)

    with old_path.open(encoding="utf-8") as f:
        old_chunks = json.load(f)

    with new_path.open(encoding="utf-8") as f:
        new_chunks = json.load(f)

    old_mst = str(old_chunks[0]["law_mst"])
    new_mst = str(new_chunks[0]["law_mst"])

    old_effective = old_chunks[0].get("effective_date")
    new_effective = new_chunks[0].get("effective_date")

    if (old_mst, old_effective) == (new_mst, new_effective):
        print("동일한 시행본입니다. 저장을 건너뜁니다.")

        return

    if output_path.exists():
        print(f"이미 저장된 개정 이력: {output_path.name}")

        return

    result = {
        "law_id": new_chunks[0]["law_id"],
        "law_name": new_chunks[0]["law_name"],
        "old_mst": old_mst,
        "new_mst": new_mst,
        "old_effective_date": old_effective,
        "new_effective_date": new_effective,
        "changes": changes,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"개정 이력 저장 완료: {output_path.name}")
