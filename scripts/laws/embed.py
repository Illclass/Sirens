"""Explicit, non-overwriting law embedding batch. Importing does no work."""
import argparse
import json
from pathlib import Path

import numpy as np

from app.paths import DATA_DIR


def embed_laws(input_dir: Path, output_dir: Path):
    vector_path = output_dir / "law_vectors.npy"
    metadata_path = output_dir / "law_metadata.json"
    if vector_path.exists() or metadata_path.exists():
        raise FileExistsError("기존 법령 벡터/메타데이터는 덮어쓰지 않습니다. 새 출력 폴더를 지정하세요.")
    chunks = []
    for path in sorted(input_dir.glob("*.json")):
        chunks.extend(json.loads(path.read_text(encoding="utf-8")))
    if not chunks:
        raise ValueError("임베딩할 법령 청크가 없습니다.")
    texts = [
        f"{chunk['law_name']}\n{chunk['article_number']} {chunk.get('article_title') or ''}\n{chunk['content']}"
        for chunk in chunks
    ]
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer("BAAI/bge-m3", local_files_only=True)
    vectors = model.encode(texts, batch_size=4, normalize_embeddings=True, show_progress_bar=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    with vector_path.open("xb") as f:
        np.save(f, vectors, allow_pickle=False)
    with metadata_path.open("x", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DATA_DIR / "chunked_laws")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    embed_laws(args.input_dir, args.output_dir)


if __name__ == "__main__":
    main()
