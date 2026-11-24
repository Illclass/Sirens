"""Backend-independent ranking utility retained from the former experiment."""
from collections import defaultdict

RRF_K = 60
TOP_K = 5

def weighted_rrf(bm25_results, dense_results, dense_weight):
    bm25_weight = 1 - dense_weight
    scores = defaultdict(float)

    for rank, item in enumerate(bm25_results, start=1):
        if bm25_weight > 0:
            scores[str(item["id"])] += bm25_weight / (RRF_K + rank)

    for rank, item in enumerate(dense_results, start=1):
        if dense_weight > 0:
            scores[str(item["id"])] += dense_weight / (RRF_K + rank)

    return sorted(
        scores,
        key=lambda doc_id: (-scores[doc_id], doc_id)
    )[:TOP_K]

