"""질문에 관련된 산업재해 뉴스를 검색합니다."""
from app.collectors.news.client import search_news
from app.news.filter import filter_accident_news
from app.news.query_generator import generate_queries


def retrieve_news(question: str) -> list[dict]:
    """질문을 기반으로 뉴스 검색 쿼리를 생성하고, 해당 쿼리로 뉴스 검색 결과를 반환"""
    queries = generate_queries(question)
    news = []

    for query in queries:
        results = search_news(query, top_k=50)
        news.extend(results)

    unique_news = list({item["url"]: item for item in news}.values())
    accident_news = filter_accident_news(unique_news)

    return accident_news[:3]
