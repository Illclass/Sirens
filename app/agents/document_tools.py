"""저장된 문서 청크를 출처별로 의미 검색하는 도구입니다(DB 읽기 전용).

document_chunks의 현재 청크 임베딩(app/embeddings.py와 같은 1536차원 모델)으로 검색합니다. 기존 검색 모듈은
제·개정 법령 한 출처만 다루므로, 에이전트용으로 출처를 고를 수 있는 조회를 따로 둡니다.
"""
from typing import Literal

from pydantic import BaseModel, Field

from app.agents.evidence import Evidence
from app.agents.tools import Tool, clip
from app.embeddings import embed_texts


SOURCES = {
    "investigation": ("MOEL_ACCIDENT_INVESTIGATION", "고용노동부 재해조사보고서"),
    "instruction": ("MOEL_INSTRUCTION", "고용노동부 훈령·예규·고시"),
    "revision": ("MOEL_REVISION", "고용노동부 최근 제·개정 법령"),
    "lawmaking": ("MOEL_LAWMAKING", "고용노동부 입법·행정예고"),
    "press": ("MOEL_PRESS", "고용노동부 보도자료"),
    "statute": ("LAW_GO_KR_STATUTES", "국가법령정보센터 법령 원문"),
    "siren": ("KOSHA_SIRENS", "KOSHA 중대재해 사이렌"),
}
SourceName = Literal["investigation", "instruction", "revision", "lawmaking", "press", "statute", "siren"]


class DocumentSearchArguments(BaseModel):
    query: str = Field(min_length=2, max_length=200, description="찾을 작업·위험·의무·제도를 담은 검색 문장")
    source: SourceName = Field(description="검색할 출처")
    top_k: int = Field(default=4, ge=1, le=6)


def _vector_literal(vector):
    return "[" + ",".join(f"{float(value):.8f}" for value in vector) + "]"


def search_chunks_by_source(connection, query, feed, top_k, *, embed=embed_texts, exclude_document=None):
    """한 출처의 현재 청크를 질의 임베딩과 가까운 순으로 돌려줍니다."""

    vector = _vector_literal(embed([query])[0])
    return connection.execute(
        """
        SELECT c.chunk_id, c.document_id, c.chunk_text, c.page_start, c.page_end, d.title, d.source_url,
               d.published_date, 1 - (c.embedding <=> %s::vector) AS similarity
        FROM public.document_chunks c
        JOIN public.source_document d ON d.document_id = c.document_id
        JOIN public.source_feed f ON f.feed_id = d.feed_id
        WHERE c.is_current AND c.embedding IS NOT NULL AND f.code = %s
          AND (%s::bigint IS NULL OR c.document_id <> %s::bigint)
        ORDER BY c.embedding <=> %s::vector, c.chunk_id
        LIMIT %s
        """,
        (vector, feed, exclude_document, exclude_document, vector, top_k),
    ).fetchall()


def document_search_tool(sources=tuple(SOURCES), *, embed=embed_texts):
    """출처를 골라 저장 문서를 검색하는 도구를 만듭니다. sources로 에이전트가 쓸 출처를 제한합니다.

    출력 근거: evidence_id "chunk:<청크 ID>", kind "document_chunk:<출처>", title 문서 제목(쪽),
              text 청크 본문, metadata 출처·게시일·유사도
    """

    allowed = {name: SOURCES[name] for name in sources}

    def run(arguments, context):
        if arguments.source not in allowed:
            raise ValueError(f"이 에이전트에서 쓰지 않는 출처입니다: {arguments.source}")

        feed, label = allowed[arguments.source]
        rows = search_chunks_by_source(context.connection, arguments.query, feed, arguments.top_k, embed=embed,
                                       exclude_document=context.extra.get("subject_document_id"))
        found = []

        for chunk_id, document_id, text, page_start, page_end, title, url, published, similarity in rows:
            pages = f" p.{page_start}" + (f"-{page_end}" if page_end and page_end != page_start else "") if page_start else ""
            found.append(Evidence(
                evidence_id=f"chunk:{chunk_id}", kind=f"document_chunk:{arguments.source}",
                title=f"{title}{pages}", text=clip(text), source_url=url,
                metadata={"source": label, "document_id": document_id,
                          "published_date": str(published) if published else None,
                          "similarity": round(float(similarity), 4)},
            ))

        return found

    names = ", ".join(f"{name}({SOURCES[name][1]})" for name in allowed)
    return Tool(
        name="search_documents",
        description=f"저장된 문서 본문을 출처별로 의미 검색한다. source: {names}. "
                    "재해조사보고서는 같은 유형 사고의 원인·대책, 고시·예규는 세부 기준, 보도자료는 정부 동향을 찾을 때 쓴다.",
        arguments=DocumentSearchArguments,
        run=run,
    )
