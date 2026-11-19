"""기존 보도자료 DB 적재 import 경로를 유지합니다."""
from app.db.moel.press import (
    EMBEDDING_DIMENSIONS, EMBEDDING_MODELS, KST,
    get_connection, get_content_date, validate_attachment,
    upsert_feed, upsert_document, upsert_content, upsert_attachment,
    upsert_chunks, save_moel_document,
)
