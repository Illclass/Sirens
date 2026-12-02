"""국가법령정보센터 원문 청크의 DB 벡터로 시행 중인 조문을 찾습니다."""
from datetime import datetime
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from app.agents.document_tools import _vector_literal
from app.agents.evidence import Evidence
from app.agents.tools import Tool, clip
from app.embeddings import embed_texts
from app.reports.daily.law_references import LAW_FEED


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


def law_search_tool(search=None, *, embed=embed_texts):
    """법령 조문 검색 도구를 만듭니다. search는 테스트에서 가짜 검색 함수로 바꿔 끼웁니다.

    출력 근거: evidence_id "law:<청크 ID>", kind "law_article",
              title "법령명 조문번호(제목)", text 조문 청크, metadata 법령명·조문번호·시행일·유사도
    """

    def run(arguments, context):
        found = []

        if search is None:
            rows = search_law_articles(context.connection, arguments.query, arguments.top_k,
                                       as_of=context.cutoff_date(), embed=embed)
        else:
            rows = search(arguments.query, top_k=arguments.top_k)

        for row in rows:
            heading = " ".join(part for part in (row.get("law_name"), row.get("article_number")) if part)
            title = f"{heading}({row['article_title']})" if row.get("article_title") else heading
            found.append(Evidence(
                evidence_id=f"law:{row.get('chunk_id') or row['id'][:16]}",
                kind="law_article", title=title or "법령 조문",
                text=clip(row.get("content")),
                source_url=row.get("source_url"),
                metadata={key: row.get(key) for key in ("law_name", "article_number", "effective_date")}
                | {"score": round(float(row.get("score", 0)), 4)},
            ))

        return found

    return Tool(
        name="search_law_articles",
        description="산업안전보건법령(법·시행령·시행규칙·안전보건기준에 관한 규칙 등) 현행 조문을 의미 검색한다. "
                    "작업·설비·위험(예: 밀폐공간 작업 전 산소농도 측정)이나 의무(예: 관리감독자 지정)로 찾는다.",
        arguments=LawSearchArguments,
        run=run,
    )
