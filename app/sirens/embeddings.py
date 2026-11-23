"""사이렌 적재·검색에 공통으로 사용하는 1536차원 임베딩."""
import numpy as np
from dotenv import load_dotenv
from openai import OpenAI

from app.paths import ENV_FILE
from app.sirens.processing import RecordError


MODEL = "text-embedding-3-small"
DIMENSIONS = 1536
MAX_INPUT_BYTES = 8000
MAX_BATCH_BYTES = 200_000
MAX_BATCH_INPUTS = 128


def validate_vectors(vectors, count):
    try:
        vectors = np.asarray(vectors, dtype=np.float32)
    except (ValueError, TypeError, OverflowError) as error:
        raise RecordError("invalid_embedding") from error

    if vectors.shape != (count, DIMENSIONS) or not np.isfinite(vectors).all():
        raise RecordError("invalid_embedding")

    return vectors


def embed_texts(texts, *, client=None):
    texts = list(texts)

    if not texts:
        return np.empty((0, DIMENSIONS), dtype=np.float32)

    if any(not isinstance(text, str) or not text.strip() for text in texts):
        raise RecordError("empty_embedding_input")
    # 자르지 않고 실패시켜 사고 본문을 보존합니다. 바이트 상한은 토큰 한도보다 보수적입니다.
    lengths = [len(text.encode("utf-8")) for text in texts]

    if any(length > MAX_INPUT_BYTES for length in lengths):
        raise RecordError("embedding_input_too_long")

    if client is None:
        load_dotenv(ENV_FILE)
        client = OpenAI(timeout=30, max_retries=2)

    vectors = []
    start = 0

    while start < len(texts):
        end, size = start, 0

        while end < len(texts) and end - start < MAX_BATCH_INPUTS:
            if end > start and size + lengths[end] > MAX_BATCH_BYTES:
                break

            size += lengths[end]
            end += 1

        response = client.embeddings.create(
            model=MODEL, dimensions=DIMENSIONS, input=texts[start:end], encoding_format="float",
        )
        batch = sorted(response.data, key=lambda item: item.index)

        if [item.index for item in batch] != list(range(end - start)):
            raise RecordError("invalid_embedding_indices")

        result = validate_vectors([item.embedding for item in batch], end - start)
        vectors.extend(result)
        start = end

    return validate_vectors(vectors, len(texts))


def embed_new_accidents(accidents):
    return embed_texts([
        f"재해유형: {accident['재해유형']}\n사고내용: {accident['내용']}"
        for accident in accidents
    ])
