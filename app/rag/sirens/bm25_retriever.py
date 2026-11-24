import os
import time

import psycopg
from dotenv import load_dotenv
from kiwipiepy import Kiwi
from rank_bm25 import BM25Okapi

from app.paths import ENV_FILE


class SirensBM25Retriever:
    def __init__(self, refresh_interval=60):
        load_dotenv(ENV_FILE)

        self.kiwi = Kiwi()
        self.refresh_interval = refresh_interval
        self.last_refresh = 0
        self.accidents = []
        self.bm25 = None

        self.refresh()

    def refresh(self):
        # PostgreSQL에서 최신 사고 데이터 조회
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            rows = conn.execute(
                """
                SELECT
                    s.id,
                    s.title,
                    s.industry,
                    a.name,
                    s.description,
                    s.prevention_measures,
                    s.source_image_url
                FROM sirens s
                LEFT JOIN accident_types a
                    ON s.accident_type_id = a.id
                ORDER BY s.id
                """
            ).fetchall()

        self.accidents = [
            {
                "id": str(row[0]),
                "title": row[1],
                "industry": row[2],
                "accident_type": row[3],
                "description": row[4],
                "prevention_measures": row[5],
                "source_image_url": row[6],
            }
            for row in rows
        ]

        # 사고유형 + 사고내용을 검색 대상으로 사용
        documents = [
            f"{a['accident_type'] or ''} {a['description'] or ''}"
            for a in self.accidents
        ]

        tokenized = [
            self.tokenize(doc) for doc in documents
        ]

        self.bm25 = BM25Okapi(tokenized) if tokenized else None
        self.last_refresh = time.monotonic()

    def tokenize(self, text: str) -> list[str]:
        stopwords = {"사고", "사망", "발생", "재해", "현장"}

        return [
            token.form
            for token in self.kiwi.tokenize(text)
            if token.tag.startswith(("N", "V", "M"))
            and token.form not in stopwords
        ]

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        if not query.strip():
            raise ValueError("검색 질문을 입력하세요.")

        if top_k < 1:
            raise ValueError("top_k는 1 이상이어야 합니다.")

        # 60초 경과 후 다음 검색 요청에서 갱신
        if time.monotonic() - self.last_refresh >= self.refresh_interval:
            self.refresh()

        if self.bm25 is None:
            return []

        query_tokens = self.tokenize(query)

        if not query_tokens:
            return []

        scores = self.bm25.get_scores(query_tokens)

        ranked_indices = sorted(
            range(len(scores)),
            key=lambda i: (-scores[i], self.accidents[i]["id"])
        )

        return [
            {
                **self.accidents[i],
                "score": float(scores[i])
            }
            for i in ranked_indices
            if scores[i] > 0
        ][:top_k]
