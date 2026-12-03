"""국가법령정보센터 원문 청크의 DB 벡터로 시행 중인 조문을 찾습니다."""
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from app.agents.document_tools import _vector_literal
from app.agents.evidence import Evidence
from app.agents.llm import DEFAULT_MODEL, parse_structured
from app.agents.tools import Tool, clip
from app.embeddings import embed_texts
from app.reports.daily.law_references import LAW_FEED, law_mentions, read_articles

ROUTING_PATH = Path(__file__).resolve().parents[1] / "reports" / "routing.json"
# 사이렌 사고 설명 앞의 날짜·시각·지역('24년 7월 8일(월) 15:03경 경남 김해시 소재)은 조문과 관련 없는 말이라 검색어에서 뺍니다.
ACCIDENT_PREFIX = re.compile(r"^\s*[‘’'`]?\d{2,4}년\s*\d{1,2}월\s*\d{1,2}일[^가-힣]*(?:\([^)]*\))?[^가-힣]*(?:경\s*)?"
                             r"(?:[가-힣]+\s+){1,3}?소재\s*")
# 사고를 막는 의무 조문을 찾을 때 벌칙·행정 절차 조문은 후보에서 뺍니다.
NON_DUTY_TITLE = re.compile(r"벌칙|과태료|양벌|규제의 재검토|영업정지|공표|형벌|자격시험|수수료|위임|청문|확인업체|자체심사"
                            r"|산업재해 발생 보고|사용 금지 공고")
POOL_PER_QUERY = 15
QUERY_SYSTEM = ("산업안전보건법령 조문 검색을 돕습니다. 입력 문장(사고·작업 설명)에서 사업주가 지켜야 할 안전조치 의무를 찾기 위한 "
                "검색 문장을 2~4개 만드세요. 각 문장은 설비·작업·위험과 의무를 담은 짧은 문장"
                "(예: '지게차 전도 방지 조치', '개구부 덮개 설치 추락 방지')입니다.")
PICK_SYSTEM = ("입력 문장(사고·작업 설명)에 직접 적용되는 산업안전보건법령 조문을 후보 목록에서 고르세요. 이 작업·설비·위험을 막기 위해 "
               "사업주에게 요구되는 안전조치 조문만 고르고, 벌칙·행정 절차·관련 없는 설비 조문은 고르지 않습니다. "
               "가장 직접 적용되는 순서로 최대 5개, 후보의 key를 그대로 씁니다. 직접 적용되는 조문이 적으면 적게 고릅니다.")


class _LawQueries(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=4)


class _ArticlePicks(BaseModel):
    articles: list[str] = Field(max_length=5)


class LawSearchArguments(BaseModel):
    query: str = Field(min_length=2, max_length=200, description="찾을 의무·작업·위험을 담은 검색 문장")
    top_k: int = Field(default=5, ge=1, le=8)


def search_law_articles(connection, query, top_k, *, as_of=None, embed=embed_texts):
    """조문마다 가장 가까운 청크 한 개를 골라 반환합니다."""

    vector = _vector_literal(embed([query])[0])
    as_of = as_of or datetime.now(ZoneInfo("Asia/Seoul")).date()

    with connection.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            WITH versions AS (
                SELECT DISTINCT ON (law_id) law_id, law_key, effective_date
                FROM public.law_versions
                WHERE effective_date <= %(as_of)s AND full_text_status = 'processed'
                ORDER BY law_id, effective_date DESC, promulgation_date DESC NULLS LAST, law_key DESC
            ), ranked AS (
                SELECT DISTINCT ON (a.id)
                    a.id::text AS id, c.chunk_id::text AS chunk_id, c.chunk_text AS content, d.source_url,
                    l.law_name, a.article_number, a.article_title,
                    COALESCE(a.article_effective_date, v.effective_date)::text AS effective_date,
                    c.embedding <=> %(vector)s::vector AS distance
                FROM versions v
                JOIN public.laws l USING (law_id)
                JOIN public.law_articles a ON a.law_key = v.law_key
                JOIN public.content_law_article ca ON ca.law_article_id = a.id
                JOIN public.document_chunks c ON c.content_id = ca.content_id
                JOIN public.source_document d ON d.document_id = c.document_id AND d.external_id = v.law_key
                JOIN public.source_feed f ON f.feed_id = d.feed_id
                WHERE f.code = %(feed)s AND d.processing_status = 'processed'
                  AND c.is_current AND c.embedding IS NOT NULL
                  AND COALESCE(a.article_effective_date, v.effective_date) <= %(as_of)s
                ORDER BY a.id, distance, c.chunk_id
            )
            SELECT *, 1 - distance AS score FROM ranked ORDER BY distance, id LIMIT %(limit)s
            """,
            {"as_of": as_of, "feed": LAW_FEED, "vector": vector, "limit": top_k},
        )
        return cur.fetchall()


def _key(row):
    return f"{row['law_name']} {row['article_number']}"


def find_applicable_articles(connection, text, *, client, model=DEFAULT_MODEL, as_of=None, embed=embed_texts, top_k=5):
    """사고·작업 설명에 직접 적용되는 안전조치 조문을 찾습니다.

    입력: connection(DB, 읽기만 함), text(사고 설명), client·model(OpenAI), as_of(시행 기준일), top_k(최대 개수)
    출력: search_law_articles와 같은 모양의 행 목록. 작업 단서 규칙에 맞는 조문을 먼저, 모델이 고른 조문을 그다음에 둡니다.
    사고 설명을 그대로 벡터 검색하면 날짜·지역과 사고 경위 문장 때문에 의무 조문이 잘 걸리지 않으므로,
    1) 날짜·지역 머리말을 뺀 설명과 모델이 만든 의무 검색 문장 2~4개로 각각 검색해 후보를 모으고(벌칙·행정 절차 조문 제외)
    2) 사이렌 조문 연결과 같은 작업 단서 규칙(routing.json law_reference_policy)으로 맞는 조문을 더한 뒤
    3) 모델이 후보 중 직접 적용되는 조문만 고릅니다. 빈 칸을 관련 없는 후보로 채우지 않습니다.
    """

    clean = ACCIDENT_PREFIX.sub("", " ".join(text.split())) or text
    queries = parse_structured(client, model, QUERY_SYSTEM, {"text": clean}, _LawQueries).queries
    pool = {}

    for query in (clean, *queries):
        rows = [row for row in search_law_articles(connection, query[:200], 40, as_of=as_of, embed=embed)
                if not NON_DUTY_TITLE.search(row["article_title"] or "")]

        for row in rows[:POOL_PER_QUERY]:
            pool.setdefault(_key(row), row)

    policy = json.loads(ROUTING_PATH.read_text(encoding="utf-8"))["law_reference_policy"]
    mentions = law_mentions({"description": text}, [], {"names": policy["names"],
                                                         "topics": policy["topics"] + policy["siren_topics"]})
    mentions = mentions or law_mentions({"description": text}, [], {"names": {}, "topics": policy["siren_fallback_topics"]})
    rules = []

    if mentions:
        with connection.cursor(row_factory=dict_row) as cur:
            found = read_articles(cur, set(mentions), as_of or datetime.now(ZoneInfo("Asia/Seoul")).date())

        for row in found.values():
            row = {**row, "id": str(row["law_article_id"]), "content": row["excerpt"], "score": 1.0}
            rules.append(_key(row))
            pool.setdefault(_key(row), row)

    candidates = [{"key": key, "title": row["article_title"], "text": (row.get("content") or "")[:220]}
                  for key, row in pool.items()]
    picks = parse_structured(client, model, PICK_SYSTEM, {"text": clean, "candidates": candidates}, _ArticlePicks).articles
    chosen = []

    for key in (*rules, *picks):
        if key in pool and key not in chosen:
            chosen.append(key)

    return [pool[key] for key in chosen[:top_k]]


def law_evidence(row):
    """조문 검색 결과 한 행을 에이전트 근거로 바꿉니다. evidence_id "law:<청크 ID>", kind "law_article"."""

    heading = " ".join(part for part in (row.get("law_name"), row.get("article_number")) if part)
    title = f"{heading}({row['article_title']})" if row.get("article_title") else heading
    return Evidence(
        evidence_id=f"law:{row.get('chunk_id') or row['id'][:16]}",
        kind="law_article", title=title or "법령 조문",
        text=clip(row.get("content")),
        source_url=row.get("source_url"),
        metadata={key: row.get(key) for key in ("law_name", "article_number", "effective_date")}
        | {"score": round(float(row.get("score", 0)), 4)},
    )


def law_search_tool(search=None, *, embed=embed_texts):
    """법령 조문 검색 도구를 만듭니다. search는 테스트에서 가짜 검색 함수로 바꿔 끼웁니다.

    출력 근거: evidence_id "law:<청크 ID>", kind "law_article",
              title "법령명 조문번호(제목)", text 조문 청크, metadata 법령명·조문번호·시행일·유사도
    """

    def run(arguments, context):
        if search is None:
            rows = search_law_articles(context.connection, arguments.query, arguments.top_k,
                                       as_of=context.cutoff_date(), embed=embed)
        else:
            rows = search(arguments.query, top_k=arguments.top_k)

        return [law_evidence(row) for row in rows]

    return Tool(
        name="search_law_articles",
        description="산업안전보건법령(법·시행령·시행규칙·안전보건기준에 관한 규칙 등) 현행 조문을 의미 검색한다. "
                    "작업·설비·위험(예: 밀폐공간 작업 전 산소농도 측정)이나 의무(예: 관리감독자 지정)로 찾는다.",
        arguments=LawSearchArguments,
        run=run,
    )
