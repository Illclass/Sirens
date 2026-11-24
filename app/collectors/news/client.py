import os
import re
import html
import requests
from app.paths import ENV_FILE
from dotenv import load_dotenv


NEWS_API_URL = "https://naverapihub.apigw.ntruss.com/search/v1/news"

def clean_text(text: str) -> str:
    """텍스트에서 HTML 태그 제거 및 공백 정리"""
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", "", text)  # HTML 태그 제거
    return text.strip()

def search_news(query: str, top_k: int = 5, sort: str = "sim", *, start: int = 1) -> list[dict]:
    """네이버 뉴스 검색 API를 사용하여 뉴스 검색"""

    if not query.strip():
        raise ValueError("검색 질문이 비어 있습니다.")

    if not 1 <= top_k <= 100:
        raise ValueError("top_k는 1에서 100 사이의 값이어야 합니다.")

    if not 1 <= start <= 1000:
        raise ValueError("start는 1에서 1000 사이의 값이어야 합니다.")

    if sort not in ["sim", "date"]:
        raise ValueError("sort는 'sim' 또는 'date' 중 하나여야 합니다.")

    load_dotenv(ENV_FILE)
    headers = {
        "X-NCP-APIGW-API-KEY-ID": os.environ["NAVER_CLIENT_ID"],
        "X-NCP-APIGW-API-KEY": os.environ["NAVER_CLIENT_SECRET"]
    }

    params = {
        "query": query,
        "display": top_k,
        "start": start,
        "sort": sort,
        "format": "json"
    }

    response = requests.get(
        NEWS_API_URL,
        headers=headers,
        params=params,
        timeout=10
    )
    response.raise_for_status()

    data = response.json()
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("네이버 뉴스 응답에 기사 목록이 없습니다.")

    results = []

    for item in data["items"]:
        if not isinstance(item, dict):
            raise ValueError("네이버 뉴스 응답의 기사 형식이 올바르지 않습니다.")
        results.append({
            "title": clean_text(item.get("title") or ""),
            "description": clean_text(item.get("description") or ""),
            "url": item.get("originallink") or item.get("link"),
            "naver_url": item.get("link"),
            "published_at": item.get("pubDate")
        })

    return results
