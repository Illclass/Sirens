"""검증된 현행 법령 원문·조문·로컬 색인을 PostgreSQL에 적재."""
import argparse
import hashlib
import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import psycopg
from botocore.exceptions import BotoCoreError, ClientError

from app.db.law_originals import CHUNK_VERSION, EXTRACTION_VERSION, save_law_originals
from app.db.moel.source import get_connection
from app.embeddings import MODEL
from app.law_index import read_index
from app.paths import DATA_DIR
from app.storage.originals import store_original_bytes
from app.storage.s3_client import S3BucketSettings, create_s3_client
from scripts.laws.chunk import article_chunks
from scripts.laws.collect import CORE_LAWS
from scripts.laws.embed import active_chunks, embedding_inputs


def _parse_date(value):
    return date.fromisoformat(value) if value else None


def _version(row):
    return row["law_id"], row["law_mst"], row["effective_date"]


def prepare_versions(data_dir):
    data_dir = Path(data_dir)
    index = data_dir / "embeddings" / "laws"
    payload = json.loads((index / "law_metadata.json").read_text(encoding="utf-8"))
    indexed, vectors = read_index(index / "law_vectors.npy", payload)
    rows = [row for row in active_chunks(data_dir / "chunked_laws" / "effective") if row["law_name"] in CORE_LAWS]

    if {row["law_name"] for row in rows} != set(CORE_LAWS) or len({_version(row) for row in rows}) != len(CORE_LAWS):
        raise ValueError("핵심 4종의 현행 조문 파일이 모두 필요합니다.")

    texts, metadata = embedding_inputs(rows)

    if metadata != indexed or not np.isfinite(vectors).all() or np.any(np.linalg.norm(vectors, axis=1) == 0):
        raise ValueError("로컬 임베딩이 현행 법령 조문과 일치하지 않습니다.")

    articles_by_version = defaultdict(list)
    for row in rows:
        articles_by_version[_version(row)].append(row)

    parts_by_version = defaultdict(list)
    for row, text, vector in zip(metadata, texts, vectors, strict=True):
        parts_by_version[_version(row)].append((row["article_number"], text, vector))

    versions = []

    for (law_id, mst, effective), articles in articles_by_version.items():
        first = articles[0]
        path = data_dir / "laws" / "effective" / f"{first['law_name']}_{law_id}_{mst}_{effective}.xml"
        raw = path.read_bytes()
        parsed = ET.fromstring(raw)

        if article_chunks(parsed, path) != articles:
            raise ValueError(f"법령 조문 청크와 XML이 다릅니다: {path.name}")

        digest = hashlib.sha256(raw).hexdigest()
        official_url = f"https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq={mst}&efYd={effective}"
        parts = defaultdict(list)

        for index_in_doc, (number, text, vector) in enumerate(parts_by_version[(law_id, mst, effective)]):
            parts[number].append((index_in_doc, text, vector))

        version_payload = [digest, EXTRACTION_VERSION, CHUNK_VERSION, MODEL,
                           [text for _, text, _ in parts_by_version[(law_id, mst, effective)]]]
        input_hash = hashlib.sha256(json.dumps(version_payload, ensure_ascii=False).encode("utf-8")).hexdigest()
        versions.append({
            "law_id": law_id, "law_name": first["law_name"], "law_mst": mst,
            "law_type": parsed.findtext("./기본정보/법종구분"),
            "law_key": f"{law_id}:{mst}:{effective}", "official_law_key": first["law_key"],
            "promulgation_date": _parse_date(first["promulgation_date"]),
            "promulgation_number": first["promulgation_number"],
            "effective_date": _parse_date(effective), "source_url": official_url,
            "sha256": digest, "input_hash": input_hash, "original_path": path,
            "articles": [
                ({**row, "article_effective_date": _parse_date(row["article_effective_date"])}, parts[row["article_number"]])
                for row in articles
            ],
        })

    return versions


def archive_versions(versions, *, settings=None, client=None):
    settings = settings or S3BucketSettings.from_environment()
    client = client if client is not None else create_s3_client(settings)
    archived = []

    for law in versions:
        law_id, mst = law["law_id"], law["law_mst"]

        if not all(isinstance(value, str) and value.isascii() and value.isdigit() for value in (law_id, mst)):
            raise ValueError("법령 원본의 법령 ID 또는 MST가 올바르지 않습니다.")

        digest = law["sha256"]
        key = f"laws/originals/{law_id}/{mst}/{law['effective_date'].isoformat()}/{digest}.xml"
        storage_key = store_original_bytes(
            key, law["original_path"].read_bytes(), digest, "application/xml", settings=settings, client=client,
        )
        archived.append({**law, "storage_key": storage_key})

    return archived


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--without-s3", action="store_true", help="XML을 로컬에 두고 PostgreSQL만 적재")
    args = parser.parse_args()

    try:
        versions = prepare_versions(args.data_dir)

        if not args.without_s3:
            versions = archive_versions(versions)

        with get_connection() as connection:
            result = save_law_originals(connection, versions)
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError, psycopg.Error, BotoCoreError, ClientError) as error:
        detail = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(json.dumps({"error": detail}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
