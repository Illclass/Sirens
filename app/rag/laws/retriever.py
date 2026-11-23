"""Search paired law artifacts locally; never associates siren vectors."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.paths import DATA_DIR


class LawRetriever:
    def __init__(self, vectors_path: Path | None = None,
                 metadata_path: Path | None = None, *, model=None):
        self.vectors = np.load(
            vectors_path or DATA_DIR / "embeddings/law_vectors.npy",
            mmap_mode="r", allow_pickle=False,
        )
        self.metadata = json.loads(Path(
            metadata_path or DATA_DIR / "embeddings/law_metadata.json"
        ).read_text(encoding="utf-8"))

        if (not isinstance(self.metadata, list) or self.vectors.ndim != 2
                or self.vectors.shape != (len(self.metadata), 1024)):
            raise ValueError("법령 벡터와 메타데이터의 개수/차원을 확인하세요.")

        norms = np.linalg.norm(self.vectors, axis=1)

        if not np.isfinite(self.vectors).all() or np.any(norms == 0):
            raise ValueError("법령 벡터에 유효하지 않은 값이 있습니다.")

        self.norms = norms
        self.model = model

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        if not query.strip():
            raise ValueError("검색 질문이 비어 있습니다.")

        if type(top_k) is not int or top_k < 1:
            raise ValueError("top_k는 양의 정수여야 합니다.")

        if self.model is None:
            from sentence_transformers import SentenceTransformer

            # Search/import must not trigger an implicit model download.
            self.model = SentenceTransformer("BAAI/bge-m3", local_files_only=True)

        vector = np.asarray(self.model.encode(query, normalize_embeddings=True))

        if vector.shape != (1024,) or not np.isfinite(vector).all():
            raise ValueError("질의 벡터는 유효한 1024차원이어야 합니다.")

        norm = np.linalg.norm(vector)

        if norm == 0:
            raise ValueError("질의 벡터가 비어 있습니다.")

        scores = (self.vectors @ vector) / (self.norms * norm)
        results = []

        for i in np.argsort(-scores, kind="stable")[:top_k]:
            chunk = self.metadata[int(i)]
            key = f"{chunk.get('law_id')}|{chunk.get('law_key')}|{chunk.get('article_number')}"
            results.append({
                "id": hashlib.sha256(key.encode("utf-8")).hexdigest(),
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
