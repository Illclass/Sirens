"""외부 웹 검색에서 언론사 기사 인용 링크를 수집합니다."""
import os
from urllib.parse import urlsplit

from openai import OpenAI, OpenAIError

from app.news.siren import original_url
from app.openai_models import COLLECTION_MODEL, is_collection_model


WEB_NEWS_FEED = "WEB_NEWS"
WEB_SEARCH_URL = "https://api.openai.com/v1/responses"


def search_web_news(accident, *, model=COLLECTION_MODEL):
    """검색 모델의 설명은 사용하지 않고 인용 링크만 원문 검증에 넘깁니다."""
    if not os.getenv("OPENAI_API_KEY"):
        return [], "missing_openai_api_key"

    query = "\n".join(
        f"{key}: {accident.get(key) or ''}"
        for key in ("accident_date", "accident_time", "region", "cause_object", "accident_type", "description")
    )

    options = {"reasoning": {"effort": "none"}} if is_collection_model(model) else {}

    try:
        with OpenAI(timeout=30, max_retries=0) as client:
            response = client.responses.create(
                model=model,
                **options,
                tools=[{"type": "web_search", "search_context_size": "medium",
                        "user_location": {"type": "approximate", "country": "KR"}}],
                tool_choice={"type": "web_search"},
                max_tool_calls=1,
                max_output_tokens=1100,
                store=False,
                instructions=(
                    "한국의 산업재해 보도를 찾으세요. 사고일과 지역, 작업 및 장비의 다른 표현을 검색하세요. "
                    "일치 가능성이 높은 언론사 원문과 전문매체 보도를 최대 8개 인용하세요. "
                    "여러 언론사가 보도했다면 같은 사고를 다룬 각 언론사의 원문을 함께 인용하세요. "
                    "검색 결과 페이지, 블로그, 여러 사고를 모은 글, 게시물 복제본과 사이렌 공지 자체는 제외하세요. "
                    "사고일에 보도가 집중됐을 것으로 보고, 지역·작업 또는 장비·재해유형과 사고일을 합쳐 검색하세요."
                ),
                input=query,
            )
    except OpenAIError as error:
        return [], type(error).__name__

    articles = {}

    for item in response.output:
        if item.type != "message":
            continue

        for content in item.content:
            if content.type != "output_text":
                continue

            for annotation in content.annotations:
                if annotation.type != "url_citation" or not annotation.title.strip():
                    continue

                try:
                    url = original_url(annotation.url)
                except ValueError:
                    continue

                host = urlsplit(url).hostname

                if host.endswith((".go.kr", ".kosha.or.kr", ".tistory.com")) or host in {
                    "kosha.or.kr", "v.daum.net", "news.nate.com", "search.naver.com", "blog.naver.com",
                    "taisafe.co.kr", "disaster.datapopcorn.ai", "hseteam.kr",
                }:
                    continue

                articles.setdefault(url, {"url": url, "title": annotation.title.strip(), "feed": WEB_NEWS_FEED})

    error = f"web_search_{response.status}" if response.status != "completed" else None
    return list(articles.values())[:8], error
