"""기존 MOEL DB 공개 이름과 공통 연결·검증 함수."""
from importlib import import_module

from app.db.moel.source import (
    EMBEDDING_DIMENSIONS, EMBEDDING_MODELS, KST,
    get_connection, get_content_date, validate_attachment,
    upsert_feed, upsert_document, upsert_attachment,
)


__all__ = [
    "EMBEDDING_DIMENSIONS", "EMBEDDING_MODELS", "KST", "get_connection", "get_content_date",
    "validate_attachment", "upsert_feed", "upsert_document", "upsert_attachment",
    "upsert_content", "upsert_chunks", "save_moel_document",
]


def __getattr__(name):
    if name in {"upsert_content", "upsert_chunks", "save_moel_document"}:
        return getattr(import_module(".press", __name__), name)

    raise AttributeError(name)
