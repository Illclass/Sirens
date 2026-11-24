"""Existing law/news retrieval orchestration; answer generation is not implemented."""
from app.rag.laws.retriever import search_laws
from app.rag.news.retriever import retrieve_news


def retrieve_all(question: str) -> dict:
    laws = search_laws(question, top_k=5)
    news = retrieve_news(question)
    return {
        "question": question,
        "quesiton": question,  # Retain the former misspelled key for existing callers.
        "laws": laws,
        "news": news,
    }
