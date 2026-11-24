"""국가법령정보센터에서 기준일에 시행 중인 법령 XML 수집."""
import argparse
import os
import sys
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

from app.paths import DATA_DIR, ENV_FILE
from scripts.laws.originals import restore_law_original


BASE_URL = "https://www.law.go.kr/DRF"
CORE_LAWS = (
    "산업안전보건법",
    "산업안전보건법 시행령",
    "산업안전보건법 시행규칙",
    "산업안전보건기준에 관한 규칙",
)
OTHER_LAWS = ("한국산업안전보건공단법", "한국산업안전보건공단법 시행령")


def publish_new(path, content):
    """같은 버전의 파일을 덮어쓰지 않으며 완성된 파일만 공개한다."""
    path.parent.mkdir(parents=True, exist_ok=True)

    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        pending = Path(out.name)

        try:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
            os.link(pending, path)
        finally:
            pending.unlink(missing_ok=True)


def _request(session, endpoint, oc, **params):
    response = session.get(
        f"{BASE_URL}/{endpoint}.do",
        params={"OC": oc, "target": "eflaw", "type": "XML", **params},
        timeout=30,
    )
    response.raise_for_status()
    return response.content


def _select_version(payload, law_name, as_of):
    versions = set()

    for item in ET.fromstring(payload).findall(".//law"):
        if (item.findtext("법령명한글") or "").strip() != law_name:
            continue

        effective = item.findtext("시행일자") or ""
        mst = item.findtext("법령일련번호") or ""
        law_id = item.findtext("법령ID") or ""

        if not all(value.isascii() and value.isdigit() for value in (effective, mst, law_id)):
            raise ValueError("법령 목록에 ID, MST 또는 시행일이 없습니다.")

        if date.fromisoformat(effective) <= as_of:
            versions.add((effective, int(mst), law_id))

    if not versions:
        raise ValueError("기준일에 시행 중인 법령을 찾지 못했습니다.")

    effective, mst, law_id = max(versions)
    return law_id, str(mst), effective


def _validate_xml(payload, law_name, law_id, effective):
    root = ET.fromstring(payload)
    fields = tuple((root.findtext(f"기본정보/{tag}") or "").strip()
                   for tag in ("법령명_한글", "법령ID", "시행일자"))

    if root.tag != "법령" or fields != (law_name, law_id, effective):
        raise ValueError("법령 본문의 법령명, ID 또는 시행일이 목록과 다릅니다.")

    if not any(node.findtext("조문여부") == "조문" for node in root.findall("조문/조문단위")):
        raise ValueError("법령 본문에 조문이 없습니다.")


def collect_law(session, oc, output_dir, law_name, as_of, *, restore_missing=True):
    listing = _request(session, "lawSearch", oc, query=law_name, display=100)
    law_id, mst, effective = _select_version(listing, law_name, as_of)
    path = Path(output_dir).resolve() / f"{law_name}_{law_id}_{mst}_{effective}.xml"

    if not path.exists() and not (restore_missing and restore_law_original(path)):
        payload = _request(session, "lawService", oc, MST=mst, efYd=effective)
        _validate_xml(payload, law_name, law_id, effective)

        try:
            publish_new(path, payload)
        except FileExistsError:
            _validate_xml(path.read_bytes(), law_name, law_id, effective)
    else:
        _validate_xml(path.read_bytes(), law_name, law_id, effective)

    return path


def collect_laws(data_dir=DATA_DIR, *, law_names=CORE_LAWS, as_of=None, restore_missing=True):
    load_dotenv(ENV_FILE)
    oc = os.getenv("LAW_API_OC")

    if not oc:
        raise ValueError("LAW_API_OC가 설정되지 않았습니다.")

    as_of = as_of or datetime.now(ZoneInfo("Asia/Seoul")).date()
    output_dir = Path(data_dir) / "laws" / "effective"
    paths, errors = [], []

    with requests.Session() as session:
        for law_name in law_names:
            try:
                paths.append(collect_law(session, oc, output_dir, law_name, as_of, restore_missing=restore_missing))
            except (OSError, ValueError, ET.ParseError, requests.RequestException) as error:
                detail = str(error) if type(error) is ValueError else type(error).__name__
                errors.append({"law_name": law_name, "error": detail})

    return paths, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="국가법령정보센터에 요청")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args()

    if not args.live:
        parser.error("실제 법령 수집을 실행하려면 --live를 명시하세요.")

    try:
        paths, errors = collect_laws(args.data_dir, law_names=CORE_LAWS + OTHER_LAWS)
    except (OSError, ValueError) as error:
        detail = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(detail, file=sys.stderr)
        return 1

    for path in paths:
        print(path)

    for error in errors:
        print(f"{error['law_name']}: {error['error']}")

    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
