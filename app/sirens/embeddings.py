"""사이렌 사고 정보의 임베딩 입력 구성과 오류 변환."""
from app import embeddings
from app.embeddings import DIMENSIONS as DIMENSIONS
from app.embeddings import MODEL as MODEL
from app.sirens.processing import RecordError


def embed_texts(texts, *, client=None):
    try:
        return embeddings.embed_texts(texts, client=client)
    except embeddings.EmbeddingError as error:
        raise RecordError(str(error)) from error


def validate_vectors(vectors, count):
    try:
        return embeddings.validate_vectors(vectors, count)
    except embeddings.EmbeddingError as error:
        raise RecordError(str(error)) from error


def embed_new_accidents(accidents):
    return embed_texts([
        f"재해유형: {accident['재해유형']}\n사고내용: {accident['내용']}"
        for accident in accidents
    ])
