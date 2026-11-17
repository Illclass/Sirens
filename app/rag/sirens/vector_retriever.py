import os
from functools import lru_cache

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from sentence_transformers import SentenceTransformer

from app.paths import ENV_FILE


@lru_cache(maxsize=1)
def get_model():
    # BGE-M3 최초 호출 시 한 번 로딩
    return SentenceTransformer(
        "BAAI/bge-m3",
        local_files_only=True
    )


class SirensVectorRetriever:
    def __init__(self):
        load_dotenv(ENV_FILE)
        self.database_url = os.environ["DATABASE_URL"]

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        if not query.strip():
            raise ValueError("검색 질문을 입력하세요.")

        if top_k < 1:
            raise ValueError("top_k는 1 이상이어야 합니다.")

        # 1. 질문 임베딩
        query_vector = get_model().encode(
            query,
            normalize_embeddings=True
        )

        # 2. pgvector 검색
        with psycopg.connect(self.database_url) as conn:
            register_vector(conn)

            rows = conn.execute(
                """
                SELECT
                    s.id,
                    s.title,
                    s.industry,
                    a.name,
                    s.description,
                    s.prevention_measures,
                    s.source_image_url,
                    s.embedding <=> %s AS distance
                FROM sirens s
                LEFT JOIN accident_types a
                    ON s.accident_type_id = a.id
                WHERE s.embedding IS NOT NULL
                ORDER BY s.embedding <=> %s, s.id
                LIMIT %s
                """,
                (query_vector, query_vector, top_k)
            ).fetchall()

        # 3. 결과 변환
        return [
            {
                "id": str(row[0]),
                "title": row[1],
                "industry": row[2],
                "accident_type": row[3],
                "description": row[4],
                "prevention_measures": row[5],
                "source_image_url": row[6],
                "distance": float(row[7]),
                "similarity": 1 - float(row[7]),
            }
            for row in rows
        ]


if __name__ == "__main__":
    retriever = SirensVectorRetriever()

    query = input("검색 질문: ")
    results = retriever.search(query)

    for i, item in enumerate(results, start=1):
        print(f"\n===== {i}위 =====")
        print(f"제목: {item['title']}")
        print(f"유사도: {item['similarity']:.4f}")
        print(f"사고내용: {item['description']}")
        print(f"출처: {item['source_image_url']}")
