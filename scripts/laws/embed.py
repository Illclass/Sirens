"""시행일 기준 법령 조문을 공통 모델로 임베딩해 로컬 색인을 저장."""
import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import numpy as np
from openai import OpenAIError

from app.embeddings import DIMENSIONS, MAX_INPUT_BYTES, MODEL, embed_texts
from app.paths import DATA_DIR


def active_chunks(input_dir):
    today = datetime.now(ZoneInfo("Asia/Seoul")).date().strftime("%Y%m%d")
    latest = {}

    for path in sorted(input_dir.glob("*.json")):
        rows = json.loads(path.read_text(encoding="utf-8"))

        if not rows:
            continue

        versions = {(str(row["law_id"]), str(row["effective_date"]), int(row["law_mst"])) for row in rows}

        if len(versions) != 1:
            raise ValueError(f"하나의 시행본만 포함해야 합니다: {path.name}")

        law_id, effective_date, mst = versions.pop()
        key = (effective_date, mst)

        if effective_date <= today and (law_id not in latest or key > latest[law_id][0]):
            latest[law_id] = (key, rows)

    return [row for _, rows in latest.values() for row in rows]


def embedding_inputs(rows):
    texts, metadata = [], []

    for row in rows:
        prefix = f"{row['law_name']}\n{row['article_number']} {row.get('article_title') or ''}\n"
        budget = MAX_INPUT_BYTES - len(prefix.encode("utf-8"))

        if budget < 4 or not row["content"].strip():
            raise ValueError("법령 조문을 임베딩할 수 없습니다.")

        remaining = row["content"]
        part = 0

        while remaining:
            fragment = remaining.encode("utf-8")[:budget].decode("utf-8", "ignore")

            if len(fragment) < len(remaining) and (boundary := fragment.rfind("\n")) >= len(fragment) // 2:
                fragment = fragment[:boundary + 1]

            texts.append(prefix + fragment)
            metadata.append({**row, "content": fragment, "part": part})
            part += 1
            remaining = remaining[len(fragment):]

    return texts, metadata


def embed_laws(input_dir: Path, output_dir: Path, *, rows=None):
    if output_dir.exists() and (not output_dir.is_dir() or any(output_dir.iterdir())):
        raise FileExistsError("기존 법령 색인을 덮어쓰지 않습니다. 새 출력 폴더를 지정하세요.")

    texts, chunks = embedding_inputs(active_chunks(input_dir) if rows is None else rows)

    if not texts:
        raise ValueError("임베딩할 법령 청크가 없습니다.")

    vectors = embed_texts(texts)

    if np.any(np.linalg.norm(vectors, axis=1) == 0):
        raise ValueError("법령 임베딩에 영벡터가 있습니다.")

    output_dir.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=output_dir.parent) as directory:
        staged = Path(directory)
        vector_path = staged / "law_vectors.npy"
        np.save(vector_path, vectors, allow_pickle=False)

        with vector_path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()

        metadata = {"model": MODEL, "dimensions": DIMENSIONS, "vectors_sha256": digest, "chunks": chunks}
        (staged / "law_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        staged.rename(output_dir)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DATA_DIR / "chunked_laws" / "effective")
    parser.add_argument("--output-dir", type=Path, default=DATA_DIR / "embeddings" / "laws")
    args = parser.parse_args(argv)

    try:
        embed_laws(args.input_dir, args.output_dir)
    except (OSError, ValueError, TypeError, KeyError, OpenAIError) as error:
        detail = str(error) if isinstance(error, (ValueError, FileExistsError)) else type(error).__name__
        print(json.dumps({"error": detail}, ensure_ascii=False), file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
