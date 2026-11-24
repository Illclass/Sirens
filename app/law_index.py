"""OpenAI 법령 로컬 색인의 벡터·메타데이터 검증."""
import hashlib

import numpy as np

from app.embeddings import DIMENSIONS, MODEL


def read_index(vector_path, payload):
    if (not isinstance(payload, dict) or payload.get("model") != MODEL
            or payload.get("dimensions") != DIMENSIONS):
        raise ValueError("법령 색인의 임베딩 모델과 차원이 다릅니다.")

    with vector_path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()

        if digest != payload.get("vectors_sha256"):
            raise ValueError("법령 벡터 파일의 해시가 색인 메타데이터와 다릅니다.")

        source.seek(0)
        vectors = np.load(source, allow_pickle=False)

    chunks = payload.get("chunks")

    if (not isinstance(chunks, list) or not chunks or not isinstance(vectors, np.ndarray)
            or vectors.dtype != np.float32
            or vectors.shape != (len(chunks), DIMENSIONS)):
        raise ValueError("법령 벡터와 메타데이터의 개수 또는 차원이 다릅니다.")

    return chunks, vectors
