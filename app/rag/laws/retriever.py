"""Search paired law artifacts locally; never associates siren vectors."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.embeddings import DIMENSIONS, embed_texts
from app.law_index import read_index
from app.paths import DATA_DIR


class LawRetriever:
    def __init__(self, vectors_path: Path | None = None, metadata_path: Path | None = None):
        directory = DATA_DIR / "embeddings" / "laws"
        vector_path = Path(vectors_path or directory / "law_vectors.npy")
        metadata_path = Path(metadata_path or directory / "law_metadata.json")
        payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        self.metadata, self.vectors = read_index(vector_path, payload)
        self.dimensions = DIMENSIONS

        if (not isinstance(self.metadata, list) or self.vectors.ndim != 2
                or self.vectors.shape != (len(self.metadata), self.dimensions)):
            raise ValueError("법령 벡터와 메타데이터의 개수/차원을 확인하세요.")

        norms = np.linalg.norm(self.vectors, axis=1)

        if not np.isfinite(self.vectors).all() or np.any(norms == 0):
            raise ValueError("법령 벡터에 유효하지 않은 값이 있습니다.")

        self.norms = norms

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        if not query.strip():
            raise ValueError("검색 질문이 비어 있습니다.")

        if type(top_k) is not int or top_k < 1:
            raise ValueError("top_k는 양의 정수여야 합니다.")

        vector = embed_texts([query])[0]

        if vector.shape != (self.dimensions,) or not np.isfinite(vector).all():
            raise ValueError(f"질의 벡터는 유효한 {self.dimensions}차원이어야 합니다.")

        norm = np.linalg.norm(vector)

        if norm == 0:
            raise ValueError("질의 벡터가 비어 있습니다.")

        scores = (self.vectors @ vector) / (self.norms * norm)
        results = []

        for i in np.argsort(-scores, kind="stable")[:top_k]:
            chunk = self.metadata[int(i)]
            key = [chunk.get(field) for field in ("law_id", "law_mst", "effective_date", "article_number", "part")]

            results.append({
                "id": hashlib.sha256("|".join(str(value) for value in key).encode("utf-8")).hexdigest(),
                "score": float(scores[i]),
                "law_name": chunk.get("law_name"),
                "article_number": chunk.get("article_number"),
                "article_title": chunk.get("article_title"),
                "effective_date": chunk.get("effective_date"),
                "content": chunk.get("content", ""),
            })

        return results


@lru_cache(maxsize=1)
def _retriever() -> LawRetriever:
    return LawRetriever()


def search_laws(query: str, top_k: int = 5) -> list[dict]:
    """Keep the existing public signature, IDs and result fields."""

    if not query.strip():
        raise ValueError("검색 질문이 비어 있습니다.")

    return _retriever().search(query, top_k)
