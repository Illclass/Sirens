import csv
import math
from collections import defaultdict

from app.paths import EVALUATION_DIR

BASE = EVALUATION_DIR
TOP_K = 5


def read_csv(filename):
    with (BASE / filename).open(
        "r", encoding="utf-8-sig", newline=""
    ) as f:
        return list(csv.DictReader(f))


def dcg(scores):
    return sum(
        (2 ** score - 1) / math.log2(rank + 1)
        for rank, score in enumerate(scores, start=1)
    )


def main():
    judgments = read_csv("judgments.csv")
    rankings = read_csv("ranking.csv")

    # 1. 사람의 관련성 평가 결과 저장
    relevance = {}
    pool = defaultdict(list)

    for row in judgments:
        raw_score = row["관련성"].strip()

        if raw_score not in ("0", "1", "2"):
            raise ValueError(
                f"관련성 미입력 또는 오류: "
                f"질문 {row['질문ID']}, 사고 {row['사고ID']}"
            )

        score = int(raw_score)
        key = (row["질문ID"], row["사고ID"])

        relevance[key] = score
        pool[row["질문ID"]].append(score)

    # 2. 질문별·가중치별 검색 결과 그룹화
    groups = defaultdict(list)

    for row in rankings:
        key = (
            row["질문ID"],
            float(row["Dense가중치"]),
        )
        groups[key].append(row)

    summary = defaultdict(list)

    # 3. nDCG@5 및 Precision@5 계산
    for (qid, weight), rows in groups.items():
        rows.sort(key=lambda x: int(x["순위"]))

        scores = [
            relevance[(qid, row["사고ID"])]
            for row in rows
        ]

        ideal = sorted(pool[qid], reverse=True)[:TOP_K]

        ideal_dcg = dcg(ideal)
        ndcg = dcg(scores) / ideal_dcg if ideal_dcg else 0.0

        precision = sum(s >= 1 for s in scores) / TOP_K

        summary[weight].append((ndcg, precision))

    # 4. 가중치별 평균 결과 출력
    print("\nDense 비중 | nDCG@5 | Precision@5")
    print("-" * 42)

    results = []

    for weight in sorted(summary):
        values = summary[weight]

        avg_ndcg = sum(v[0] for v in values) / len(values)
        avg_precision = sum(v[1] for v in values) / len(values)

        results.append((weight, avg_ndcg, avg_precision))

        print(
            f"{weight:>8.0%} | "
            f"{avg_ndcg:.4f} | "
            f"{avg_precision:.4f}"
        )

    # 5. 최적 가중치 출력
    best = max(results, key=lambda x: (x[1], x[2]))

    print("\n최적 Dense 가중치:", f"{best[0]:.0%}")
    print("BM25 가중치:", f"{1 - best[0]:.0%}")
    print("최고 nDCG@5:", round(best[1], 4))


if __name__ == "__main__":
    main()
