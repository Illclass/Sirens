
import json
import os
from pathlib import Path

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


def main() -> dict:
    load_dotenv(ENV_FILE)

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

    summary = {
        "scanned": 0,
        "duplicates": 0,
        "missing_identity": 0,
        "pending": 0,
        "inserted": 0,
        "linked_existing": 0,
    }

    with psycopg.connect(database_url, connect_timeout=5) as conn:
        require_schema_ready(conn)
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
        register_vector(conn)
        writer = LinkWriter(conn)

        pending = []
        seen_ids = set()
        seen_urls = set()
        seen_titles = set()

        # 1. 구조화 JSON에서 DB에 없는 사고만 선택
        for path in sorted(STRUCTURED_DIR.glob("*.json")):
            summary["scanned"] += 1
            data = json.loads(path.read_text(encoding="utf-8"))

            if not data.get("id") or not data.get("이미지링크"):
                summary["missing_identity"] += 1
                continue

            accident = transform_siren(data)

            # 같은 배치 안에서도 동일 사고를 여러 번 임베딩하지 않습니다.
            if (
                accident["id"] in seen_ids
                or accident["source_image_url"] in seen_urls
                or accident["title"] in seen_titles
            ):
                summary["duplicates"] += 1
                continue

            exists = conn.execute(
                """
                SELECT 1 FROM public.sirens
                WHERE id = %s
                   OR source_image_url = %s
                   OR title = %s
                LIMIT 1
                """,
                (
                    accident["id"],
                    accident["source_image_url"],
                    accident["title"],
                ),
            ).fetchone()

            if exists:
                summary["duplicates"] += 1
                summary["linked_existing"] += int(writer.link_existing(accident))
                continue

            # 기존 DB 행은 건드리지 않고 신규 적재 대상만 검증합니다.
            SirenData.model_validate(data)

            if not accident["description"] or not accident["prevention_measures"]:
                raise ValueError(f"사고경위 또는 예방대책이 없습니다: {path.name}")

            pending.append(accident)
            seen_ids.add(accident["id"])
            seen_urls.add(accident["source_image_url"])
            seen_titles.add(accident["title"])

        summary["pending"] = len(pending)

        if not pending:
            print("DB에 저장할 신규 사고가 없습니다.")
            return summary

        print(f"신규 사고 {len(pending)}건 발견")

        # 2. 재해유형을 먼저 확인해 불필요한 모델 실행을 막습니다.
        accident_types = {
            name: record_id
            for record_id, name in conn.execute(
                "SELECT id, name FROM public.accident_types"
            ).fetchall()
        }

        for accident in pending:
            if accident["accident_type"] not in accident_types:
                raise ValueError(
                    f"등록되지 않은 재해유형: {accident['accident_type']}"
                )

            accident["accident_type_id"] = accident_types[accident["accident_type"]]

        # 3. DB에 없는 사고만 로컬 BGE-M3로 임베딩합니다.
        embedding_inputs = [
            {
                "재해유형": a["accident_type"],
                "내용": a["description"],
            }
            for a in pending
        ]

        vectors = embed_new_accidents(embedding_inputs)
        vectors = np.asarray(vectors, dtype=np.float32)

        # zip이 개수 불일치를 숨겨 일부 사고를 누락시키지 않게 검증합니다.
        if vectors.shape != (len(pending), 1024):
            raise ValueError(
                f"임베딩 크기가 맞지 않습니다: {vectors.shape}, "
                f"필요한 크기: ({len(pending)}, 1024)"
            )

        if not np.isfinite(vectors).all():
            raise ValueError("임베딩에 유효하지 않은 숫자가 있습니다.")

        # 4. 공통 콘텐츠·문서·첨부·재해유형 연결까지 같은 트랜잭션으로 저장합니다.
        for accident, vector in zip(pending, vectors, strict=True):
            if store_new_record(conn, writer, accident, vector):
                summary["inserted"] += 1
            else:
                summary["duplicates"] += 1

        conn.commit()

        print(f"신규 사고 {summary['inserted']}건 DB 저장 완료")

        return summary


if __name__ == "__main__":
    main()
