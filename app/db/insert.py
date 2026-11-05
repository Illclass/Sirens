
import json
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb

from app.paths import DATA_DIR, ENV_FILE
from app.db.transform import transform_siren
from scripts.sirens.embed import embed_new_accidents


STRUCTURED_DIR = DATA_DIR / "sirens/structured"


def main():
    load_dotenv(ENV_FILE)

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

    with psycopg.connect(database_url) as conn:
        register_vector(conn)

        pending = []

        # 1. 구조화 JSON에서 DB에 없는 사고만 선택
        for path in sorted(STRUCTURED_DIR.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))

            if not data.get("id") or not data.get("이미지링크"):
                continue

            accident = transform_siren(data)

            exists = conn.execute(
                """
                SELECT 1 FROM sirens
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

            if not exists:
                pending.append(accident)

        if not pending:
            print("DB에 저장할 신규 사고가 없습니다.")
            return

        print(f"신규 사고 {len(pending)}건 발견")

        # 2. 신규 사고만 임베딩
        vectors = embed_new_accidents([
            {
                "재해유형": a["accident_type"],
                "내용": a["description"],
            }
            for a in pending
        ])

        # 3. 사고 정보 + 임베딩 DB 저장
        for accident, vector in zip(pending, vectors):
            accident_type = conn.execute(
                "SELECT id FROM accident_types WHERE name = %s",
                (accident["accident_type"],),
            ).fetchone()

            if not accident_type:
                raise ValueError(
                    f"등록되지 않은 재해유형: {accident['accident_type']}"
                )

            conn.execute(
                """
                INSERT INTO sirens (
                    id, title, industry, accident_type_id,
                    accident_date, accident_time,
                    published_date, published_time,
                    description, prevention_measures,
                    source_image_url, image_url, embedding
                )
                VALUES (
                    %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s,
                    %s, %s
                )
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    accident["id"],
                    accident["title"],
                    accident["industry"],
                    accident_type[0],
                    accident["accident_date"] or None,
                    accident["accident_time"] or None,
                    accident["published_date"] or None,
                    accident["published_time"] or None,
                    accident["description"],
                    Jsonb(accident["prevention_measures"]),
                    accident["source_image_url"],
                    accident["image_url"],
                    vector,
                ),
            )

        conn.commit()

        print(f"신규 사고 {len(pending)}건 저장 처리 완료")


if __name__ == "__main__":
    main()
