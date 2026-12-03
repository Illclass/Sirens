"""사이렌에 저장된 벡터로 과거의 유사 사고를 찾습니다."""

import re
from collections import defaultdict

from app.news.siren import accident_clues, accident_kind, compact


MAX_CANDIDATES = 24
MAX_LINKS = 2
MIN_SIMILARITY = 0.68
WORK_TERMS = (
    ("운반", "하역", "상차", "하차", "인양", "양중", "적재"),
    ("설치", "조립", "체결"),
    ("해체", "철거"),
    ("정비", "보수", "수리", "점검"),
    ("용접", "용단"),
    ("절단", "절삭", "재단"),
    ("청소", "세척"),
)
# 질식·중독은 설비 이름이나 작업 동사보다 '밀폐된 설비 내부에 들어가 작업했다'는 점이 같은 사고입니다.
# 예: 저장탱크 내부 배출 작업 질식과 반응기 내부 흡수제 교체 질식. 다른 재해유형에는 '내부'가 너무 넓어 쓰지 않습니다.
CONFINED_TYPES = ("질식", "중독", "중독·질식")
CONFINED_TERMS = ("밀폐공간", "내부", "탱크", "반응기", "배관", "맨홀", "정화조", "집수정", "피트", "저장조")


# '바닥으로 떨어져'의 바닥처럼 어느 사고에나 나오는 말은 설비 단서로 보지 않습니다.
GENERIC_OBJECTS = ("바닥", "지면", "현장", "작업장")
# 설비가 넘어진 사고와 설비에서 물건이 떨어진 사고는 설비가 같아도 다른 사고입니다(예: 지게차 전도와 지게차 포크 낙하물).
TOPPLE_TERMS = ("전도", "넘어", "뒤집", "쓰러")


def _matching_work(accident, candidate):
    """같은 설비(설비 단서가 있으면 반드시) 또는 같은 작업 묶음이고, 설비가 넘어진 사고끼리인지 봅니다."""

    _, objects, _, _ = accident_clues(accident)
    objects = [term for term in objects if term not in GENERIC_OBJECTS]
    # '이동식크레인'과 '크레인'이 함께 잡히면 더 구체적인 이름으로만 찾습니다(이동식 크레인 전도 ≠ 천장크레인 인양물 사고).
    objects = [term for term in objects if not any(term != other and term in other for other in objects)]
    current_text = compact(accident["description"] or "")
    candidate_text = compact(candidate["description"] or "")
    candidate_object = compact(candidate["cause_object"] or "")

    # 질식·중독의 '쓰러져'는 설비가 넘어진 것이 아니고, 설비 이름이 달라도 밀폐된 설비 내부 작업이면 같은 사고입니다.
    if accident_kind(accident) in CONFINED_TYPES and all(any(term in text for term in CONFINED_TERMS)
                                                         for text in (current_text, candidate_text)):
        return True

    if any(term in current_text for term in TOPPLE_TERMS) != any(term in candidate_text for term in TOPPLE_TERMS):
        return False

    # 설비 단서가 있는 사고는 같은 설비 사고만 연결합니다. 작업 동사(설치·운반·청소)만 같은 사고는 다른 위험입니다.
    if objects:
        return any(term in candidate_text or candidate_object and candidate_object in term for term in objects)

    groups = WORK_TERMS + ((CONFINED_TERMS,) if accident_kind(accident) in CONFINED_TYPES else ())

    return any(
        any(term in current_text for term in group) and any(term in candidate_text for term in group)
        for group in groups
    )


def read_similar_accidents(cur, sirens, before):
    """같은 재해유형 또는 중독·질식 그룹에서 작업 단서가 유사한 이전 게시분을 반환합니다."""

    if not sirens:
        return {}

    cur.execute(
        """
        SELECT seed.id AS seed_id, neighbor.* FROM public.sirens seed
        LEFT JOIN public.accident_types seed_type ON seed_type.id = seed.accident_type_id
        LEFT JOIN public.content seed_content ON seed_content.content_id = seed.content_id
        CROSS JOIN LATERAL (
            SELECT s.id AS siren_id, s.accident_date, s.accident_time, s.region, s.cause_object,
                   s.description, s.source_image_url AS source_url,
                   1 - (s.embedding <=> seed.embedding) AS similarity
            FROM public.sirens s
            LEFT JOIN public.accident_types candidate_type ON candidate_type.id = s.accident_type_id
            LEFT JOIN public.content c ON c.content_id = s.content_id
            WHERE seed.embedding IS NOT NULL AND s.embedding IS NOT NULL
              AND s.id <> seed.id
              AND (s.accident_type_id = seed.accident_type_id
                   OR (seed_type.name = ANY(%(confined_types)s) AND candidate_type.name = ANY(%(confined_types)s)))
              AND COALESCE((c.content_date AT TIME ZONE 'Asia/Seoul')::date, s.published_date) < %(before)s
              AND s.accident_date < COALESCE(seed.accident_date,
                  (seed_content.content_date AT TIME ZONE 'Asia/Seoul')::date, seed.published_date)
              AND s.source_image_url ~* '^https?://'
            ORDER BY s.embedding <=> seed.embedding, s.id
            LIMIT %(limit)s
        ) neighbor
        WHERE seed.id = ANY(%(ids)s::uuid[]) AND neighbor.similarity >= %(similarity)s
        ORDER BY seed.id, neighbor.similarity DESC, neighbor.siren_id
        """,
        {"ids": [row["siren_id"] for row in sirens], "before": before,
         "similarity": MIN_SIMILARITY, "limit": MAX_CANDIDATES, "confined_types": list(CONFINED_TYPES)},
    )
    seeds = {row["siren_id"]: row for row in sirens}
    similar = defaultdict(list)
    seen = defaultdict(set)

    for row in cur.fetchall():
        seed_id = row["seed_id"]

        if len(similar[seed_id]) >= MAX_LINKS or not _matching_work(seeds[seed_id], row):
            continue

        event_key = (row["accident_date"], row["accident_time"], row["region"])

        if not all(event_key):
            event_key = (row["accident_date"], compact(row["description"] or ""))

        if event_key in seen[seed_id]:
            continue

        seen[seed_id].add(event_key)
        description = " ".join((row["description"] or "").split())
        summary = re.sub(r"^.*?\)\s*\d{1,2}:\d{2}\s*경\s*", "", description)
        similar[seed_id].append({
            "siren_id": str(row["siren_id"]),
            "accident_date": row["accident_date"],
            "summary": summary[:159].rstrip() + "…" if len(summary) > 160 else summary,
            "source_url": row["source_url"],
        })

    return similar
