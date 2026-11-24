"""산업안전 핵심 4종의 현행 XML 수집부터 PostgreSQL 적재까지 실행."""
import argparse
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from openai import OpenAIError

from app.db.moel.source import get_connection
from app.law_index import read_index
from app.paths import DATA_DIR
from scripts.laws import embed, load
from scripts.laws.chunk import chunk_file
from scripts.laws.collect import collect_laws


def run(data_dir=DATA_DIR, *, restore_missing=True):
    data_dir = Path(data_dir).resolve()
    paths, errors = collect_laws(data_dir, restore_missing=restore_missing)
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


def _matching_index(path, metadata):
    try:
        payload = json.loads((path / "law_metadata.json").read_text(encoding="utf-8"))

        if payload.get("chunks") != metadata:
            return False

        read_index(path / "law_vectors.npy", payload)
        return True
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def run_pipeline(data_dir=DATA_DIR, *, archive_originals=True):
    data_dir = Path(data_dir).resolve()
    result = run(data_dir, restore_missing=archive_originals)

    if result["failed"]:
        return result

    chunk_dir = data_dir / "chunked_laws" / "effective"
    base_index = data_dir / "embeddings" / "laws"
    stage = "embed"

    try:
        rows = [row for row in embed.active_chunks(chunk_dir) if row["law_name"] in load.CORE_LAWS]
        _, metadata = embed.embedding_inputs(rows)
        collected = {(doc["law_id"], doc["mst"], doc["effective_date"]) for doc in result["documents"]}
        indexed = {(row["law_id"], row["law_mst"], row["effective_date"]) for row in metadata}

        if indexed != collected or len(collected) != len(load.CORE_LAWS):
            raise ValueError("현행 수집 결과와 임베딩할 핵심 4종 시행본이 일치하지 않습니다.")

        version = hashlib.sha256(json.dumps(metadata, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        index = base_index

        if not _matching_index(base_index, metadata):
            index = base_index / "versions" / version

            if not _matching_index(index, metadata):
                embed.embed_laws(chunk_dir, index, rows=rows)

        stage = "load"
        with get_connection() as connection:
            result["loaded"] = load.load_versions(data_dir, connection, archive_originals=archive_originals, index_dir=index)
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError, psycopg.Error,
            BotoCoreError, ClientError, OpenAIError) as error:
        detail = str(error) if isinstance(error, ValueError) else type(error).__name__
        result["errors"].append({"stage": stage, "error": detail})
        result["failed"] += 1

    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="호환 옵션. 기본 실행에서 국가법령정보센터에 요청")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--chunk-only", action="store_true", help="수집·청킹까지만 실행")
    parser.add_argument("--without-s3", action="store_true", help="S3 보관 없이 PostgreSQL에 적재")
    args = parser.parse_args()

    try:
        if args.chunk_only:
            result = run(args.data_dir, restore_missing=not args.without_s3)
        else:
            result = run_pipeline(args.data_dir, archive_originals=not args.without_s3)
    except (OSError, ValueError, BotoCoreError, ClientError) as error:
        detail = str(error) if isinstance(error, ValueError) else type(error).__name__
        result = {"documents": [], "failed": 1, "errors": [{"error": detail}]}

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
