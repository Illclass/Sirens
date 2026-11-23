"""법령 XML의 조·항·호·목을 조문 단위로 청킹."""
import argparse
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from app.paths import DATA_DIR
from scripts.laws.collect import publish_new
from scripts.laws.compare import save_changes
from scripts.laws.originals import restore_law_original


TEXT_TAGS = {"조문내용", "항내용", "호내용", "목내용"}


def article_chunks(root, xml_path):
    info = root.find("기본정보")

    if info is None:
        raise ValueError("법령 XML에 기본정보가 없습니다.")

    law_name = (info.findtext("법령명_한글") or "").strip()
    law_id = info.findtext("법령ID")
    effective = info.findtext("시행일자")

    if not law_name or not (law_id or "").isdigit() or not (effective or "").isdigit():
        raise ValueError("법령 XML에 법령명, ID 또는 시행일이 없습니다.")

    prefix = re.escape(law_name)
    pattern = rf"{prefix}_{law_id}_([0-9]+)_{effective}" if xml_path.parent.name == "effective" else rf"{prefix}_([0-9]+)"
    match = re.fullmatch(pattern, xml_path.stem)

    if not match:
        raise ValueError("법령 XML의 버전과 파일명이 일치하지 않습니다.")

    metadata = {
        "law_name": law_name, "law_id": law_id, "law_mst": match[1],
        "law_key": root.get("법령키"),
        "promulgation_date": info.findtext("공포일자"),
        "promulgation_number": info.findtext("공포번호"),
        "effective_date": effective,
    }
    chunks = []

    for article in root.findall(".//조문단위"):
        if article.findtext("조문여부") != "조문":
            continue

        number = article.findtext("조문번호")
        branch = article.findtext("조문가지번호")
        content = "\n".join(node.text.strip() for node in article.iter()
                            if node.tag in TEXT_TAGS and node.text and node.text.strip())

        if not number or not content:
            continue

        chunks.append({
            **metadata,
            "article_number": f"제{number}조" + (f"의{branch}" if branch and branch != "0" else ""),
            "article_title": article.findtext("조문제목"),
            "content": content,
            "article_effective_date": article.findtext("조문시행일자"),
        })

    if not chunks or len({row["article_number"] for row in chunks}) != len(chunks):
        raise ValueError("법령 조문이 비어 있거나 번호가 중복됐습니다.")

    return chunks


def chunk_file(xml_path, output_dir):
    chunks = article_chunks(ET.parse(xml_path).getroot(), xml_path)
    path = output_dir / f"{xml_path.stem}.json"

    try:
        publish_new(path, json.dumps(chunks, ensure_ascii=False, indent=2).encode("utf-8"))
    except FileExistsError:
        if json.loads(path.read_text(encoding="utf-8")) != chunks:
            raise ValueError("기존 법령 청크가 원문과 다릅니다.")

    return path, chunks


def compare_previous(data_dir, path, current):
    candidates = []

    for previous_path in path.parent.glob("*.json"):
        if previous_path == path:
            continue

        previous_chunks = json.loads(previous_path.read_text(encoding="utf-8"))

        if not previous_chunks:
            continue

        previous = previous_chunks[0]
        previous_date = previous.get("promulgation_date")
        current_date = current.get("promulgation_date")

        if (previous["law_id"] == current["law_id"] and previous_date and current_date
                and previous_date < current_date):
            candidates.append((previous_date, previous_path))

    if not candidates:
        return

    latest_date = max(day for day, _ in candidates)
    latest = [file for day, file in candidates if day == latest_date]

    if len(latest) == 1:
        old_mst = latest[0].stem.rsplit("_", 1)[-1]
        name = f"{current['law_name']}_{old_mst}_{current['law_mst']}.json"
        save_changes(latest[0], path, data_dir / "law_changes" / name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    data_dir = parser.parse_args(argv).data_dir.resolve()
    originals = data_dir / "laws"
    output_dir = data_dir / "chunked_laws"
    effective = originals / "effective"
    legacy_paths = {path for path in originals.glob("*.xml") if path.stem.rsplit("_", 1)[-1].isdigit()}
    archived = {marker.with_name(marker.name.removesuffix(".archive.json"))
                for marker in effective.glob("*.xml.archive.json")}
    effective_paths = set(effective.glob("*.xml")) | archived

    if not legacy_paths and not effective_paths:
        print("청킹할 법령 XML 또는 S3 보관 기록이 없습니다.", file=sys.stderr)
        return 1

    failed = False

    for xml_path in sorted(legacy_paths) + sorted(effective_paths):
        try:
            if xml_path.parent == effective:
                restore_law_original(xml_path)
                path, chunks = chunk_file(xml_path, output_dir / "effective")
            else:
                path, chunks = chunk_file(xml_path, output_dir)
                compare_previous(data_dir, path, chunks[0])
        except (OSError, ValueError, ET.ParseError, KeyError, TypeError) as error:
            detail = str(error) if isinstance(error, ValueError) else type(error).__name__
            print(f"{xml_path.name}: {detail}", file=sys.stderr)
            failed = True
            continue

        print(f"{path.name}: {len(chunks)}개")

    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
