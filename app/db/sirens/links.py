"""사이렌과 공통 콘텐츠·원문·첨부를 한 트랜잭션 안에서 연결"""
import hashlib
import json
import uuid
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from app.collectors.kosha.client import BOARD_URL
from app.db.sirens.evidence import EvidenceIndex
from app.sirens.embeddings import MODEL, DIMENSIONS


FIELDS = (
    "id",
    "content_id",
    "title",
    "region",
    "industry",
    "accident_type_id",
    "cause_object",
    "accident_date",
    "accident_time",
    "published_date",
    "published_time",
    "description",
    "prevention_measures",
    "source_image_url",
    "image_key",
    "accident_type",
)

SELECT_SIRENS = """
    SELECT s.id, s.content_id, s.title, s.region, s.industry, s.accident_type_id,
           s.cause_object, s.accident_date, s.accident_time, s.published_date,
           s.published_time, s.description, s.prevention_measures,
           s.source_image_url, s.image_key, t.name
    FROM public.sirens s
    LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
"""


def read_records(connection):
    rows = connection.execute(SELECT_SIRENS + " ORDER BY s.id").fetchall()

    return [dict(zip(FIELDS, row, strict=True)) for row in rows]


def content_date(accident):
    if accident.get("published_date"):
        day = accident["published_date"]
        clock = accident.get("published_time")
        source = "published"
    else:
        day = accident.get("accident_date")
        clock = accident.get("accident_time")
        source = "accident"

    if day is None:
        return datetime.now(ZoneInfo("Asia/Seoul")), "migration_time"

    if isinstance(day, str):
        day = date.fromisoformat(day)

    if isinstance(clock, str):
        clock = time.fromisoformat(clock)

    value = datetime.combine(day, clock or time.min, tzinfo=ZoneInfo("Asia/Seoul"))

    return value, source


def registration_date(payload):
    if isinstance(payload, dict) and isinstance(payload.get("frstRegDt"), str):
        try:
            return date.fromisoformat(payload["frstRegDt"].replace(".", "-"))
        except ValueError:
            pass

    return None


class LinkWriter:
    def __init__(self, connection, evidence=None):
        self.connection = connection
        self.evidence = evidence or EvidenceIndex()

        # 수집 경로는 한 번 등록하고 기존 feed_id를 계속 사용
        self.feed_id = connection.execute(
            """
            INSERT INTO public.source_feed (
                code, organization, name, dataset_type, list_url
            ) VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (code) DO UPDATE SET
                updated_at = NOW()
            RETURNING feed_id
            """,
            ("KOSHA_SIRENS", "KOSHA", "중대재해 사이렌", "SIREN", BOARD_URL),
        ).fetchone()[0]

    def create_content(self, accident):
        timestamp, _ = content_date(accident)
        title = accident.get("title") or f"사이렌 {accident['id']}"

        return self.connection.execute(
            """
            INSERT INTO public.content (content_type, title, preview, content_date)
            VALUES (%s, %s, %s, %s)
            RETURNING content_id
            """,
            ("SIREN", title[:500], (accident.get("description") or "")[:200], timestamp),
        ).fetchone()[0]

    def link_existing(self, candidate):
        rows = self.connection.execute(
            SELECT_SIRENS + """
            WHERE s.id = %s OR s.source_image_url = %s
            FOR UPDATE OF s
            """,
            (candidate["id"], candidate["source_image_url"]),
        ).fetchall()

        if len(rows) != 1:
            raise ValueError("동일 사고의 UUID·출처 대응이 모호합니다. 기존 행은 보존했습니다.")

        accident = dict(zip(FIELDS, rows[0], strict=True))

        if candidate.get("image_key"):
            source_mismatch = (
                accident.get("source_image_url") and candidate.get("source_image_url")
                and accident["source_image_url"] != candidate["source_image_url"]
            )

            if source_mismatch or (str(accident["id"]) != str(candidate["id"]) and (
                not candidate.get("source_image_url")
                or accident["source_image_url"] != candidate["source_image_url"]
            )):
                raise ValueError("이미지 URL 갱신 대상의 UUID·출처가 다릅니다.")

            self.connection.execute(
                "UPDATE public.sirens SET image_key = %s WHERE id = %s",
                (candidate["image_key"], accident["id"]),
            )
            accident["image_key"] = candidate["image_key"]

        created = accident["content_id"] is None
        self.link_record(accident)

        return created

    def link_record(self, accident, *, vector=None):
        record_id = str(accident["id"])
        content_id = accident.get("content_id")

        if content_id is None:
            content_id = self.create_content(accident)
            self.connection.execute(
                "UPDATE public.sirens SET content_id = %s WHERE id = %s AND content_id IS NULL",
                (content_id, record_id),
            )

        evidence = self.evidence.resolve(accident)

        if accident.get("image_key"):
            digest = accident["image_key"].rsplit("/", 1)[1].split(".")[0]

            if evidence["sha256"] is not None and evidence["sha256"] != digest:
                raise ValueError("원본 이미지 키와 파일 해시가 다릅니다.")

            evidence["sha256"] = digest

        title = accident.get("title") or f"사이렌 {record_id}"
        _, date_source = content_date(accident)
        first_attachment = None

        for document in evidence["documents"]:
            metadata = {
                "post_id": document["post_id"],
                "legacy_siren_id": record_id if not document["post_id"] else None,
                "source_url_missing": evidence["source_url_missing"],
            }
            payload = document["raw_payload"]
            registered = registration_date(payload) if document["post_id"] else None
            payload_hash = None

            if payload is not None:
                payload_hash = hashlib.sha256(
                    json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
                ).hexdigest()

            # 게시물 번호가 확인된 경우에만 게시물 단위로 연결
            document_id = self.connection.execute(
                """
                INSERT INTO public.source_document (
                    feed_id, external_id, source_url, title, document_kind,
                    published_date, published_time, body_text, metadata,
                    raw_payload, payload_hash, processing_status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (feed_id, external_id) DO UPDATE SET
                    metadata = source_document.metadata || EXCLUDED.metadata,
                    raw_payload = COALESCE(EXCLUDED.raw_payload, source_document.raw_payload),
                    payload_hash = COALESCE(EXCLUDED.payload_hash, source_document.payload_hash),
                    published_date = CASE WHEN %s THEN EXCLUDED.published_date
                                          ELSE source_document.published_date END,
                    published_time = CASE WHEN %s THEN NULL ELSE source_document.published_time END,
                    body_text = COALESCE(source_document.body_text, EXCLUDED.body_text),
                    updated_at = NOW()
                RETURNING document_id
                """,
                (
                    self.feed_id, document["external_id"],
                    BOARD_URL if document["post_id"] else evidence["source_url"],
                    document["title"] or title,
                    "SIREN_POST" if document["post_id"] else "SIREN_ATTACHMENT",
                    registered or accident.get("published_date"),
                    None if registered else accident.get("published_time"),
                    None if document["post_id"] else evidence["extracted_text"],
                    Jsonb(metadata), Jsonb(payload) if payload else None,
                    payload_hash, "pending", registered is not None, registered is not None,
                ),
            ).fetchone()[0]

            attachment_id, attachment_hash = self.connection.execute(
                """
                INSERT INTO public.document_attachment (
                    document_id, external_file_key, original_filename, source_url,
                    storage_key, mime_type, sha256, extracted_text, processing_status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (document_id, external_file_key) DO UPDATE SET
                    original_filename = COALESCE(document_attachment.original_filename, EXCLUDED.original_filename),
                    storage_key = COALESCE(EXCLUDED.storage_key, document_attachment.storage_key),
                    sha256 = COALESCE(document_attachment.sha256, EXCLUDED.sha256),
                    extracted_text = COALESCE(document_attachment.extracted_text, EXCLUDED.extracted_text),
                    processing_status = 'processed'
                RETURNING attachment_id, sha256
                """,
                (
                    document_id, evidence["file_key"], evidence["filename"],
                    evidence["source_url"], accident.get("image_key"),
                    evidence["mime_type"], evidence["sha256"],
                    evidence["extracted_text"], "processed",
                ),
            ).fetchone()

            item_metadata = {
                "siren_id": record_id,
                "ocr_engine": evidence["ocr_engine"],
                "warnings": evidence["warnings"],
                "content_date_source": "registered" if registered else date_source,
                "chunk_text_source": "sirens_type_and_description",
            }

            if vector is not None:
                item_metadata.update(
                    legacy_link=False,
                    embedding_model=MODEL,
                    embedding_dimensions=DIMENSIONS,
                )
            elif accident.get("content_id") is None:
                item_metadata["legacy_link"] = True

            owner = self.connection.execute(
                """
                INSERT INTO public.content_document (
                    content_id, document_id, item_key, item_metadata
                ) VALUES (%s, %s, %s, %s)
                ON CONFLICT (document_id, item_key) DO UPDATE SET
                    item_metadata = content_document.item_metadata || EXCLUDED.item_metadata
                RETURNING content_id
                """,
                (content_id, document_id, evidence["file_key"], Jsonb(item_metadata)),
            ).fetchone()[0]

            if owner != content_id:
                raise ValueError("동일 첨부가 다른 콘텐츠에 연결돼 있습니다. 병합하지 않고 중단합니다.")

            self.connection.execute(
                """
                INSERT INTO public.content_attachment (content_id, attachment_id)
                VALUES (%s, %s) ON CONFLICT DO NOTHING
                """,
                (content_id, attachment_id),
            )

            completed = self.connection.execute(
                """
                SELECT external_file_key FROM public.document_attachment
                WHERE document_id = %s AND processing_status = 'processed'
                """,
                (document_id,),
            ).fetchall()
            complete = document["lookup_complete"] and set(document["expected_files"]) <= {row[0] for row in completed}
            self.connection.execute(
                "UPDATE public.source_document SET processing_status = %s WHERE document_id = %s",
                ("processed" if complete else "partial", document_id),
            )

            if first_attachment is None:
                first_attachment = (document_id, attachment_id, attachment_hash)

        # 재게시 이력이 있어도 최초로 확인된 게시판 등록일을 목록에 사용합니다.
        posts = self.connection.execute(
            """
            SELECT d.raw_payload
            FROM public.content_document cd JOIN public.source_document d USING (document_id)
            WHERE cd.content_id = %s AND d.feed_id = %s AND d.document_kind = 'SIREN_POST'
            """,
            (content_id, self.feed_id),
        ).fetchall()
        first_registration = min(
            (day for (payload,) in posts if (day := registration_date(payload)) is not None),
            default=None,
        )

        if first_registration is not None:
            timestamp = datetime.combine(first_registration, time.min, tzinfo=ZoneInfo("Asia/Seoul"))
            self.connection.execute(
                """
                UPDATE public.content SET content_date = %s
                WHERE content_id = %s AND content_date IS DISTINCT FROM %s
                """,
                (timestamp, content_id, timestamp),
            )

        if accident.get("accident_type_id") is not None:
            self.connection.execute(
                """
                INSERT INTO public.content_accident_type (content_id, accident_type_id)
                VALUES (%s, %s) ON CONFLICT DO NOTHING
                """,
                (content_id, accident["accident_type_id"]),
            )

        # 신규 건은 실제 임베딩 입력을, 기존 건은 저장된 사고 정보를 검색에 연결
        # 기존 벡터는 DB 안에서 그대로 복사하며 재임베딩하거나 원본을 수정하지 않음
        if first_attachment:
            document_id, attachment_id, attachment_hash = first_attachment
            text = (
                f"재해유형: {accident['accident_type']}\n"
                f"사고내용: {accident['description']}"
            )
            parameters = (
                str(uuid.uuid5(uuid.NAMESPACE_URL, f"siren-chunk:{record_id}:0")),
                document_id,
                attachment_id,
                content_id,
                text,
                accident.get("image_key"),
                attachment_hash,
            )
            input_hash = hashlib.sha256(text.encode()).hexdigest()

            if vector is None:
                self.connection.execute(
                    """
                    INSERT INTO public.document_chunks (
                        chunk_id, document_id, attachment_id, content_id,
                        chunk_index, chunk_text, source_file_key, source_sha256, embedding, input_hash
                    )
                    SELECT %s, %s, %s, %s, 0, %s, %s, %s, s.embedding, %s
                    FROM public.sirens s WHERE s.id = %s
                    ON CONFLICT (chunk_id) DO UPDATE SET
                        source_file_key = COALESCE(document_chunks.source_file_key, EXCLUDED.source_file_key),
                        source_sha256 = COALESCE(document_chunks.source_sha256, EXCLUDED.source_sha256)
                    """,
                    (*parameters, input_hash, record_id),
                )
            else:
                self.connection.execute(
                    """
                    INSERT INTO public.document_chunks (
                        chunk_id, document_id, attachment_id, content_id,
                        chunk_index, chunk_text, source_file_key, source_sha256, embedding, input_hash
                    ) VALUES (%s, %s, %s, %s, 0, %s, %s, %s, %s, %s)
                    ON CONFLICT (chunk_id) DO UPDATE SET
                        source_file_key = COALESCE(document_chunks.source_file_key, EXCLUDED.source_file_key),
                        source_sha256 = COALESCE(document_chunks.source_sha256, EXCLUDED.source_sha256)
                    """,
                    (*parameters, vector, input_hash),
                )
                self.connection.execute(
                    "UPDATE public.source_feed SET last_success_at = NOW() WHERE feed_id = %s",
                    (self.feed_id,),
                )

        return content_id
