
import json
import os

import numpy as np
import psycopg
from psycopg.errors import UniqueViolation
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb

from app.paths import DATA_DIR, ENV_FILE
from app.db.transform import transform_siren
from app.ocr.structure import SirenData
from app.db.links import LinkWriter
from app.db.schema import MIGRATION_LOCK, require_schema_ready
from app.db.sirens_lookup import is_duplicate, load_accident_types
from app.sirens_processing import FailureHistory, RecordError, fingerprint, validate_attempts
from scripts.sirens.embed import embed_new_accidents


STRUCTURED_DIR = DATA_DIR / "sirens/structured"


class DuplicateRecord(Exception):
    """동시 적재가 먼저 완료된 경우 새 부모 행까지 함께 되돌립니다."""


def store_new_record(connection, writer, accident, vector) -> bool:
    try:
        # 부모 생성 후 INSERT가 경합해도 고아 콘텐츠가 남지 않게 저장점을 씁니다.
        with connection.transaction():
            content_id = writer.create_content(accident)
            cursor = connection.execute(
                """
                INSERT INTO public.sirens (
                    id, title, industry, accident_type_id,
                    accident_date, accident_time,
                    published_date, published_time,
                    description, prevention_measures,
                    source_image_url, image_url, embedding,
                    content_id, region, cause_object
                )
                VALUES (
                    %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s, %s, %s
                )
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    accident["id"],
                    accident["title"],
                    accident["industry"],
                    accident["accident_type_id"],
                    accident["accident_date"] or None,
                    accident["accident_time"] or None,
                    accident["published_date"] or None,
                    accident["published_time"] or None,
                    accident["description"],
                    Jsonb(accident["prevention_measures"]),
                    accident["source_image_url"],
                    accident["image_url"],
                    vector,
                    content_id,
                    accident.get("region"),
                    accident.get("cause_object"),
                ),
            )

            if cursor.rowcount != 1:
                raise DuplicateRecord()

            writer.link_record({**accident, "content_id": content_id}, vector=vector)

    except (DuplicateRecord, UniqueViolation):
        writer.link_existing(accident)
        return False

    return True


def main(*, max_attempts: int = 3, retry_failed: bool = False,
         require_image_url: bool = False, allowed_files: set[str] | None = None) -> dict:
    validate_attempts(max_attempts)
    load_dotenv(ENV_FILE)
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

    history = FailureHistory(
        STRUCTURED_DIR.parent / "failures/insert.json", max_attempts,
        retry_failed=retry_failed,
    )
    summary = {
        "scanned": 0, "duplicates": 0, "missing_identity": 0,
        "pending": 0, "inserted": 0, "linked_existing": 0,
        "failed": 0, "held": 0, "upload_skipped": 0, "errors": [],
    }

    with psycopg.connect(database_url, connect_timeout=5) as conn:
        require_schema_ready(conn)
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
        register_vector(conn)
        accident_types = load_accident_types(conn)
        writer = LinkWriter(conn)
        # 설정·공통 feed 등록을 확정하고 이후 사고마다 독립 트랜잭션을 엽니다.
        conn.commit()
        seen_ids, seen_urls, seen_titles = set(), set(), set()

        for path in sorted(STRUCTURED_DIR.glob("*.json")):
            summary["scanned"] += 1
            if allowed_files is not None and path.name not in allowed_files:
                summary["upload_skipped"] += 1
                continue
            key = path.name
            version = "unreadable"
            stage = "validation"
            try:
                contents = path.read_bytes()
                version = fingerprint(contents)
                data = json.loads(contents)
                if not isinstance(data, dict):
                    raise RecordError("invalid_record_object")
                if not data.get("id") or not data.get("이미지링크"):
                    summary["missing_identity"] += 1
                    raise RecordError("missing_identity")
                accident = transform_siren(data)
                if require_image_url and not accident["image_url"]:
                    raise RecordError("original_image_not_uploaded")

                if (
                    accident["id"] in seen_ids
                    or accident["source_image_url"] in seen_urls
                    or accident["title"] in seen_titles
                ):
                    summary["duplicates"] += 1
                    history.clear(key)
                    continue

                # SQL 오류·연결 실패도 해당 건의 트랜잭션만 되돌립니다.
                with conn.transaction():
                    conn.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
                    if is_duplicate(conn, accident["id"], accident["source_image_url"], accident["title"]):
                        summary_linked = int(writer.link_existing(accident))
                        inserted = False
                    else:
                        if history.held(key, version):
                            summary["held"] += 1
                            print(f"적재 보류: {path.name} (재시도 한도 도달)")
                            continue
                        SirenData.model_validate(data)
                        if not accident["description"] or not accident["prevention_measures"]:
                            raise RecordError("missing_description_or_prevention")
                        if accident["accident_type"] not in accident_types:
                            raise RecordError("unregistered_accident_type")
                        accident["accident_type_id"] = accident_types[accident["accident_type"]]
                        summary["pending"] += 1
                        stage = "embedding"
                        vectors = np.asarray(embed_new_accidents([{
                            "재해유형": accident["accident_type"],
                            "내용": accident["description"],
                        }]), dtype=np.float32)
                        if vectors.shape != (1, 1024) or not np.isfinite(vectors).all():
                            raise RecordError("invalid_embedding")
                        stage = "insert"
                        inserted = store_new_record(conn, writer, accident, vectors[0])
                        summary_linked = 0
                # 트랜잭션 COMMIT 성공 후에만 완료로 집계합니다.
                summary["inserted" if inserted else "duplicates"] += 1
                summary["linked_existing"] += summary_linked
                seen_ids.add(accident["id"])
                seen_urls.add(accident["source_image_url"])
                seen_titles.add(accident["title"])
            except Exception as error:
                # JSON을 읽거나 검증하기도 전에 실패한 입력에도 한도를 적용합니다.
                if history.held(key, version):
                    summary["held"] += 1
                    print(f"적재 보류: {path.name} (재시도 한도 도달)")
                    continue
                row = history.fail(key, version, stage, error)
                summary["failed"] += 1
                summary["errors"].append({"file": path.name, **row})
                print(f"적재 실패: {path.name}: {row['reason']} ({row['error_type']})")
                continue
            history.clear(key)

    print(f"DB 저장: {summary['inserted']}건, 실패: {summary['failed']}건, 보류: {summary['held']}건")
    return summary


if __name__ == "__main__":
    result = main()
    raise SystemExit(1 if result["failed"] or result["held"] else 0)
