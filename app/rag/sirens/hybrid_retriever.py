
from app.rag.ranking import weighted_rrf
from app.rag.sirens.bm25_retriever import SirensBM25Retriever
from app.rag.sirens.vector_retriever import SirensVectorRetriever


class SirensHybridRetriever:
    def __init__(self, dense_weight: float = 0.5):
        if not 0 <= dense_weight <= 1:
            raise ValueError("dense_weight는 0~1 사이여야 합니다.")

        self.bm25 = SirensBM25Retriever()
        self.vector = SirensVectorRetriever()
        self.dense_weight = dense_weight

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        if not query.strip():
            raise ValueError("검색 질문을 입력하세요.")

        if top_k < 1:
            raise ValueError("top_k는 1 이상이어야 합니다.")

        # 최종 5건보다 넓게 후보 검색
        candidate_k = max(top_k * 4, 20)

        bm25_results = self.bm25.search(query, candidate_k)
        vector_results = self.vector.search(query, candidate_k)

        # UUID 기준으로 결과 통합
        result_map = {
            item["id"]: item
            for item in bm25_results + vector_results
        }

        # Weighted Reciprocal Rank Fusion
        ranked_ids = weighted_rrf(
            bm25_results,
            vector_results,
            self.dense_weight
        )

        return [
            result_map[record_id]
            for record_id in ranked_ids[:top_k]
        ]


if __name__ == "__main__":
    retriever = SirensHybridRetriever(dense_weight=0.5)

    query = input("검색 질문: ")
    results = retriever.search(query)

    for i, item in enumerate(results, start=1):
        print(f"\n===== {i}위 =====")
        print(f"제목: {item['title']}")
        print(f"재해유형: {item['accident_type']}")
        print(f"사고내용: {item['description']}")
        print(f"예방대책: {item['prevention_measures']}")
        print(f"출처: {item['source_image_url']}")
