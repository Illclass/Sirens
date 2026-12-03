"""KOSHA 게시글 본문이 카드와 다른 사고 문장이라 잘못 저장된 사이렌 사고 내용을 카드 기준으로 고칩니다.

내용 첫머리의 사고 시각이 카드에서 읽은 사고시간과 다른 7건(2025년 2~6월 게시분)을 카드 원본을 보고 고친 값이
description_corrections.json에 있습니다. 사이렌 행(사고 내용·지역·기인물·임베딩), 수집 소식 미리보기,
검색 청크(본문·임베딩)를 함께 고칩니다. 테이블 구조는 바꾸지 않습니다.

    python -B -m scripts.sirens.correct_descriptions            # 바뀔 내용만 출력
    python -B -m scripts.sirens.correct_descriptions --apply    # DATABASE_URL에 반영
"""
import argparse
import hashlib
import json
import os
import uuid
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from app.paths import ENV_FILE
from app.sirens.embeddings import embed_texts, validate_vectors

CORRECTIONS = Path(__file__).with_name("description_corrections.json")


def vector_literal(values):
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    load_dotenv(ENV_FILE)
    corrections = json.loads(CORRECTIONS.read_text(encoding="utf-8"))

    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as connection:
        rows = {str(key): (content_id, kind, description) for key, content_id, kind, description in connection.execute(
            """
            SELECT s.id, s.content_id, t.name, s.description FROM public.sirens s
            LEFT JOIN public.accident_types t ON t.id = s.accident_type_id WHERE s.id = ANY(%s::uuid[])
            """, ([item["id"] for item in corrections],)).fetchall()}
        pending = [item for item in corrections if item["id"] in rows and rows[item["id"]][2] != item["description"]]

        for item in pending:
            print(f"{item['card']}\n  전: {rows[item['id']][2]}\n  후: {item['description']}")

        if not args.apply or not pending:
            print(f"고칠 사이렌 {len(pending)}건" + ("" if args.apply else " (--apply로 반영)"))
            return 0

        texts = [f"재해유형: {rows[item['id']][1]}\n사고내용: {item['description']}" for item in pending]
        vectors = embed_texts(texts)
        validate_vectors(vectors, len(texts))

        with connection.transaction():
            for item, text, vector in zip(pending, texts, vectors):
                content_id = rows[item["id"]][0]
                literal = vector_literal(vector)
                connection.execute(
                    "UPDATE public.sirens SET description = %s, region = %s, cause_object = %s, embedding = %s::vector "
                    "WHERE id = %s", (item["description"], item["region"], item["cause_object"], literal, item["id"]))
                connection.execute("UPDATE public.content SET preview = %s WHERE content_id = %s",
                                   (item["description"], content_id))
                connection.execute(
                    "UPDATE public.document_chunks SET chunk_text = %s, embedding = %s::vector, input_hash = %s "
                    "WHERE chunk_id = %s",
                    (text, literal, hashlib.sha256(text.encode()).hexdigest(),
                     str(uuid.uuid5(uuid.NAMESPACE_URL, f"siren-chunk:{item['id']}:0"))))
        print(f"반영 {len(pending)}건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
