"""Search paired law artifacts locally; never associates siren vectors."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.embeddings import DIMENSIONS, MODEL, embed_texts
from app.paths import DATA_DIR


class LawRetriever:
    def __init__(self, vectors_path: Path | None = None,
                 metadata_path: Path | None = None, *, model=None):
        legacy = DATA_DIR / "embeddings"
        current = legacy / "laws"
        has_current = any((current / name).exists() for name in ("law_vectors.npy", "law_metadata.json"))
        directory = current if vectors_path is None and metadata_path is None and has_current else legacy
        vector_path = Path(vectors_path or directory / "law_vectors.npy")
        metadata_path = Path(metadata_path or directory / "law_metadata.json")
        payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        self.legacy = isinstance(payload, list)

        if self.legacy:
            self.metadata = payload
            self.dimensions = 1024
        else:
            if (not isinstance(payload, dict) or payload.get("model") != MODEL
                    or payload.get("dimensions") != DIMENSIONS):
                raise ValueError("법령 색인의 임베딩 모델과 차원이 다릅니다.")

            with vector_path.open("rb") as source:
                digest = hashlib.file_digest(source, "sha256").hexdigest()

            if digest != payload.get("vectors_sha256"):
                raise ValueError("법령 벡터 파일의 해시가 색인 메타데이터와 다릅니다.")

            self.metadata = payload.get("chunks")
            self.dimensions = DIMENSIONS

        self.vectors = np.load(vector_path, mmap_mode="r", allow_pickle=False)

        if (not isinstance(self.metadata, list) or self.vectors.ndim != 2
                or self.vectors.shape != (len(self.metadata), self.dimensions)):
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

        if self.legacy and self.model is None:
            from sentence_transformers import SentenceTransformer

            # Search/import must not trigger an implicit model download.
            self.model = SentenceTransformer("BAAI/bge-m3", local_files_only=True)

        if self.model is None:
            vector = embed_texts([query])[0]
        else:
            vector = np.asarray(self.model.encode(query, normalize_embeddings=True))

        if vector.shape != (self.dimensions,) or not np.isfinite(vector).all():
            raise ValueError(f"질의 벡터는 유효한 {self.dimensions}차원이어야 합니다.")

        norm = np.linalg.norm(vector)

        if norm == 0:
            raise ValueError("질의 벡터가 비어 있습니다.")

        scores = (self.vectors @ vector) / (self.norms * norm)
        results = []

        for i in np.argsort(-scores, kind="stable")[:top_k]:
            chunk = self.metadata[int(i)]
            if self.legacy:
                key = [chunk.get("law_id"), chunk.get("law_key"), chunk.get("article_number")]
            else:
                key = [chunk.get(field) for field in
                       ("law_id", "law_mst", "effective_date", "article_number", "part")]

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
