"""법령 조문 검색 도구입니다. 기존 search_laws(app/rag/laws/retriever.py)를 수정 없이 감쌉니다.

대상은 로컬 색인에 있는 산업안전보건법령(법·시행령·시행규칙·안전보건기준규칙 등)의 현행 조문입니다.
"""
from pydantic import BaseModel, Field

from app.agents.evidence import Evidence
from app.agents.tools import Tool, clip
from app.rag.laws.retriever import search_laws


class LawSearchArguments(BaseModel):
    query: str = Field(min_length=2, max_length=200, description="찾을 의무·작업·위험을 담은 검색 문장")
    top_k: int = Field(default=5, ge=1, le=8)


def law_search_tool(search=search_laws):
    """법령 조문 검색 도구를 만듭니다. search는 테스트에서 가짜 검색 함수로 바꿔 끼웁니다.

    출력 근거: evidence_id "law:<조문 ID 앞 16자>", kind "law_article",
              title "법령명 조문번호(제목)", text 조문 본문, metadata 법령명·조문번호·시행일·유사도
    """

    def run(arguments, context):
        found = []

        for row in search(arguments.query, top_k=arguments.top_k):
            heading = " ".join(part for part in (row.get("law_name"), row.get("article_number")) if part)
            title = f"{heading}({row['article_title']})" if row.get("article_title") else heading
            found.append(Evidence(
                evidence_id=f"law:{row['id'][:16]}", kind="law_article", title=title or "법령 조문",
                text=clip(row.get("content")),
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
