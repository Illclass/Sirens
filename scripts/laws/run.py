"""산업안전 핵심 4종의 현행 XML을 받아 조문 청크로 저장."""
import argparse
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from app.paths import DATA_DIR
from scripts.laws.chunk import chunk_file
from scripts.laws.collect import collect_laws


def run(data_dir=DATA_DIR):
    data_dir = Path(data_dir).resolve()
    paths, errors = collect_laws(data_dir)
    output = data_dir / "chunked_laws" / "effective"
    documents = []

    for xml in paths:
        try:
            path, chunks = chunk_file(xml, output)
        except (OSError, ValueError, ET.ParseError) as error:
            errors.append({"xml": str(xml), "error": str(error)})
            continue

        meta = chunks[0]
        documents.append({
            "law_name": meta["law_name"], "law_id": meta["law_id"], "mst": meta["law_mst"],
            "effective_date": meta["effective_date"], "chunk_count": len(chunks),
            "xml": str(xml), "chunks": str(path),
        })

    return {"documents": documents, "failed": len(errors), "errors": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="국가법령정보센터에 요청")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args()

    if not args.live:
        parser.error("실제 법령 수집을 실행하려면 --live를 명시하세요.")

    try:
        result = run(args.data_dir)
    except (OSError, ValueError) as error:
        result = {"documents": [], "failed": 1, "errors": [{"error": str(error)}]}

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
