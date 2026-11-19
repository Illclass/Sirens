"""Embed only explicitly supplied new records; never rebuild existing siren vectors."""
import argparse
import json
import uuid
from pathlib import Path
from functools import lru_cache

import numpy as np

from app.db.loader import load_sirens


def embed_sirens(input_path: Path, output_dir: Path):
    vector_path = output_dir / "siren_vectors.npy"
    metadata_path = output_dir / "siren_metadata.json"
    if vector_path.exists() or metadata_path.exists():
        raise FileExistsError("기존 벡터는 덮어쓰지 않습니다. 새 출력 폴더를 지정하세요.")
    accidents = load_sirens(input_path)
    if not accidents:
        raise ValueError("신규 사고 JSON 목록이 비어 있습니다.")
    existing_ids = {str(item['id']) for item in load_sirens()}
    ids = []
    for accident in accidents:
        record_id = accident.get("id")
        if not record_id:
            raise ValueError("UUID가 확정된 신규 데이터만 입력하세요. 이 도구는 UUID를 생성하지 않습니다.")
        ids.append(str(uuid.UUID(str(record_id))))
    if len(ids) != len(set(ids)) or existing_ids.intersection(ids):
        raise ValueError("중복 UUID 또는 기존 사고가 포함되어 있습니다. 기존 임베딩은 재생성하지 않습니다.")
    texts = [f"재해유형: {a['재해유형']}\n사고내용: {a['내용']}" for a in accidents]
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer("BAAI/bge-m3", local_files_only=True)
    vectors = model.encode(texts, batch_size=16, show_progress_bar=True, normalize_embeddings=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    with vector_path.open("xb") as f:
        np.save(f, vectors, allow_pickle=False)
    with metadata_path.open("x", encoding="utf-8") as f:
        json.dump(accidents, f, ensure_ascii=False, indent=2)


@lru_cache(maxsize=1)
def _new_accident_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer("BAAI/bge-m3", local_files_only=True)


def embed_new_accidents(accidents):
    if not accidents:
        return np.empty((0, 1024), dtype=np.float32)

    texts = [
        f"재해유형: {a['재해유형']}\n사고내용: {a['내용']}"
        for a in accidents
    ]

    model = _new_accident_model()

    return model.encode(
        texts,
        batch_size=16,
        normalize_embeddings=True
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="UUID가 확정된 신규 사고 목록 JSON")
    parser.add_argument("--output-dir", type=Path, required=True, help="기존 데이터와 분리된 새 폴더")
    args = parser.parse_args()
    embed_sirens(args.input, args.output_dir)


if __name__ == "__main__":
    main()
