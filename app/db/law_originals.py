"""시행일별 법령 원문, 조문, 임베딩을 기존 법령·문서 테이블에 연결."""
from uuid import NAMESPACE_URL, uuid5

from pgvector import Vector
from psycopg.types.json import Jsonb

from app.db.moel.law import upsert_content
from app.db.moel.schema import check_database
from app.db.moel.source import mark_feed_success, upsert_document, upsert_feed
from app.embeddings import DIMENSIONS, MODEL


FEED = {
    "code": "LAW_GO_KR_STATUTES", "organization": "MOLEG", "name": "국가법령정보센터 법령 원문",
    "dataset_type": "LAW", "list_url": "https://www.law.go.kr/lsSc.do",
}
EXTRACTION_VERSION = "law-original-xml-v1"
CHUNK_VERSION = "law-article-parts-v1"
LAW_COLUMNS = {
    "laws": {"law_id", "law_name", "law_type"},
    "law_versions": {"law_key", "law_id", "promulgation_date", "promulgation_number", "effective_date",
                     "full_text_status"},
    "law_articles": {"id", "law_key", "article_key", "article_order", "article_number", "article_title",
                     "content", "article_effective_date", "embedding"},
    "content_law_article": {"content_id", "law_article_id"},
}


def check_law_database(connection):
    check_database(connection)
    rows = connection.execute("""
        SELECT table_name, column_name FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = ANY(%s)
        """, (list(LAW_COLUMNS),)).fetchall()

    for table, columns in LAW_COLUMNS.items():
        if missing := columns - {name for target, name in rows if target == table}:
            raise ValueError(f"법령 테이블 컬럼 누락: {table}.{', '.join(sorted(missing))}")

    embedding = connection.execute("""
        SELECT format_type(atttypid, atttypmod) FROM pg_attribute
        WHERE attrelid = 'law_articles'::regclass AND attname = 'embedding' AND NOT attisdropped
        """).fetchone()

    if embedding != (f"vector({DIMENSIONS})",):
        raise ValueError("법령 조문 벡터의 DB 차원이 색인과 다릅니다.")


def _save_article(cur, document_id, law, order, article, parts):
    number = article["article_number"]
    title = " ".join(p for p in (law["law_name"], number, article["article_title"]) if p)
    content_id = upsert_content(cur, document_id, {
        "external_id": number, "title": title, "published_date": law["effective_date"],
        "body_text": article["content"],
    })
    cur.execute("""
        INSERT INTO law_articles (
            law_key, article_key, article_order, article_number, article_title,
            content, article_effective_date, embedding
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (law_key, article_key) DO UPDATE SET
            article_order = EXCLUDED.article_order, article_number = EXCLUDED.article_number,
            article_title = EXCLUDED.article_title, content = EXCLUDED.content,
            article_effective_date = EXCLUDED.article_effective_date, embedding = EXCLUDED.embedding
        RETURNING id
        """, (law["law_key"], number, order, number, article["article_title"], article["content"],
              article["article_effective_date"], Vector(parts[0][2]) if len(parts) == 1 else None))
    article_id = cur.fetchone()[0]
    cur.execute("""
        INSERT INTO content_law_article (content_id, law_article_id) VALUES (%s, %s)
        ON CONFLICT DO NOTHING
        """, (content_id, article_id))

    for part, (index, text, vector) in enumerate(parts):
        chunk_id = uuid5(NAMESPACE_URL, f"{law['source_url']}/{law['input_hash']}/{number}/{part}")
        cur.execute("""
            INSERT INTO document_chunks AS saved (
                chunk_id, document_id, content_id, source_file_key, source_sha256, extraction_version,
                chunker_version, input_hash, chunk_index, chunk_text, embedding, is_current
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
            ON CONFLICT (chunk_id) DO UPDATE SET is_current = TRUE,
                source_file_key = COALESCE(EXCLUDED.source_file_key, saved.source_file_key)
            WHERE (saved.document_id, saved.content_id, saved.source_sha256, saved.chunk_index,
                   saved.chunk_text, saved.embedding)
                  IS NOT DISTINCT FROM
                  (EXCLUDED.document_id, EXCLUDED.content_id, EXCLUDED.source_sha256,
                   EXCLUDED.chunk_index, EXCLUDED.chunk_text, EXCLUDED.embedding)
            RETURNING chunk_id
            """, (chunk_id, document_id, content_id, law.get("storage_key"), law["sha256"], EXTRACTION_VERSION,
                  CHUNK_VERSION, law["input_hash"], index, text, Vector(vector)))

        if cur.fetchone() is None:
            raise ValueError("기존 법령 청크의 연결·텍스트 또는 벡터가 달라졌습니다.")


def save_law_originals(connection, versions):
    check_law_database(connection)
    results = []

    with connection.transaction(), connection.cursor() as cur:
        feed_id = upsert_feed(cur, FEED)

        for law in versions:
            cur.execute("""
                INSERT INTO laws (law_id, law_name, law_type) VALUES (%s, %s, %s)
                ON CONFLICT (law_id) DO UPDATE SET law_name = EXCLUDED.law_name, law_type = EXCLUDED.law_type
                """, (law["law_id"], law["law_name"], law["law_type"]))
            cur.execute("""
                INSERT INTO law_versions (
                    law_key, law_id, promulgation_date, promulgation_number, effective_date, full_text_status
                ) VALUES (%s, %s, %s, %s, %s, 'processed')
                ON CONFLICT (law_key) DO UPDATE SET full_text_status = EXCLUDED.full_text_status
                WHERE (law_versions.law_id, law_versions.promulgation_date, law_versions.promulgation_number,
                       law_versions.effective_date) IS NOT DISTINCT FROM
                      (EXCLUDED.law_id, EXCLUDED.promulgation_date, EXCLUDED.promulgation_number,
                       EXCLUDED.effective_date)
                RETURNING law_key
                """, (law["law_key"], law["law_id"], law["promulgation_date"],
                      law["promulgation_number"], law["effective_date"]))

            if cur.fetchone() is None:
                raise ValueError("기존 법령 시행본의 식별 정보가 다릅니다.")

            cur.execute("""
                SELECT payload_hash, metadata->>'original_storage_key'
                FROM source_document WHERE feed_id = %s AND external_id = %s
                """, (feed_id, law["law_key"]))
            previous = cur.fetchone()

            if previous is not None and previous[0] != law["sha256"]:
                raise ValueError("같은 시행본 키에 다른 XML 원본이 저장돼 있습니다.")

            if previous is not None and previous[1] is not None and law.get("storage_key") is None:
                law = {**law, "storage_key": previous[1]}

            metadata = {
                "law_key": law["law_key"], "official_law_key": law["official_law_key"],
                "law_id": law["law_id"], "law_mst": law["law_mst"],
                "effective_date": law["effective_date"].isoformat(),
            }

            if law.get("storage_key") is not None:
                metadata["original_storage_key"] = law["storage_key"]

            document_id = upsert_document(cur, feed_id, {
                "external_id": law["law_key"], "source_url": law["source_url"], "title": law["law_name"],
                "published_date": law["promulgation_date"], "document_kind": "law_original",
                "payload_hash": law["sha256"], "metadata": metadata,
            })
            cur.execute(
                "UPDATE document_chunks SET is_current = FALSE WHERE document_id = %s AND is_current",
                (document_id,),
            )

            for order, (article, parts) in enumerate(law["articles"], start=1):
                _save_article(cur, document_id, law, order, article, parts)

            cur.execute("""
                UPDATE source_document SET processing_status = 'processed',
                    metadata = metadata || %s
                WHERE document_id = %s
                """, (Jsonb({"embedding_model": MODEL, "embedding_dimensions": DIMENSIONS}), document_id))

            results.append({"law_key": law["law_key"], "document_id": document_id,
                            "articles": len(law["articles"]),
                            "chunks": sum(len(parts) for _, parts in law["articles"])})

        if results:
            mark_feed_success(cur, feed_id, results[-1]["document_id"])

    return results
