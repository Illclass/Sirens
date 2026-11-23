"""MOEL 공통 적재 테이블과 임베딩 차원 검사."""
from app.db.moel.source import EMBEDDING_DIMENSIONS


REQUIRED_COLUMNS = {
    "source_feed": {"feed_id", "code", "organization", "name", "dataset_type", "list_url",
                    "last_success_at", "updated_at"},
    "source_document": {"document_id", "feed_id", "external_id", "source_url", "title", "document_kind",
                        "department_name", "contact_phone", "source_category", "published_date", "published_time", "body_text",
                        "metadata", "raw_payload",
                        "payload_hash", "processing_status", "retry_count", "retry_at", "last_error", "updated_at"},
    "content": {"content_id", "content_type", "title", "preview", "content_date"},
    "content_document": {"content_id", "document_id", "item_key"},
    "document_attachment": {"attachment_id", "document_id", "external_file_key", "original_filename",
                            "source_url", "storage_key", "mime_type", "sha256", "processing_status",
                            "retry_count", "retry_at", "last_error"},
    "content_attachment": {"content_id", "attachment_id"},
    "document_chunks": {"chunk_id", "document_id", "attachment_id", "content_id", "source_file_key",
                        "source_sha256", "extraction_version", "chunker_version", "is_current", "chunk_index",
                        "page_start", "page_end", "chunk_text", "embedding", "input_hash"},
}


def check_database(connection):
    for table, required in REQUIRED_COLUMNS.items():
        if connection.execute("SELECT to_regclass(%s)", (table,)).fetchone()[0] is None:
            raise ValueError(f"DB 적재 테이블이 없습니다: {table}")

        columns = connection.execute(
            "SELECT attname FROM pg_attribute WHERE attrelid=to_regclass(%s) "
            "AND attnum > 0 AND NOT attisdropped", (table,),
        ).fetchall()

        missing = required - {row[0] for row in columns}

        if missing:
            raise ValueError(f"DB 적재 컬럼이 없습니다: {table}.{', '.join(sorted(missing))}")

    definition = connection.execute(
        "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
        "WHERE attrelid='document_chunks'::regclass AND attname='embedding' AND NOT attisdropped"
    ).fetchone()

    if not definition or definition[0] != f"vector({EMBEDDING_DIMENSIONS})":
        raise ValueError("DB와 임베딩 차원이 다릅니다.")
