"""사이렌과 별도로 확인한 사고 기사를 적재하고 같은 사고의 사이렌에 재사용합니다."""
import os
import re
from concurrent.futures import ThreadPoolExecutor

import psycopg
from dotenv import load_dotenv
from openai import OpenAI, OpenAIError
from psycopg.types.json import Jsonb

from app.collectors.news.article import read_article
from app.db.news.articles import lock_articles, store_article
from app.news.discovery import AccidentNews, extract_accident, place_matches, possible_duplicate
from app.news.siren import SEOUL, accident_clues, accident_kind, article_identity, compact, original_url
from app.news.summary import summarize_article
from app.news.verification import match_article
from app.paths import ENV_FILE


SERIOUS = re.compile(r"사망|숨져|숨졌|숨진|숨지|중상|중태")
WORKPLACE = re.compile(r"근로자|노동자|작업|공장|공사|사업장|현장|직원")


def find_standalone_article(connection, accident):
    """공식 사고 설명과 저장된 원문이 일치하는 대표 기사 콘텐츠 ID를 찾습니다."""
    if not accident["accident_date"]:
        return None

    day = accident["accident_date"].isoformat()
    rows = connection.execute(
        """
        SELECT cd.content_id, d.published_date, d.body_text, d.metadata->'accident_news'
        FROM public.source_document d
        JOIN public.content_document cd ON cd.document_id = d.document_id AND cd.item_key = 'article'
        WHERE d.document_kind = 'NEWS_ARTICLE' AND d.metadata->'accident_news'->>'accident_date' = %s
        """,
        (day,),
    ).fetchall()
    matching = set()
    _, objects, _, _ = accident_clues(accident)
    official_place = f"{accident['region'] or ''} {accident['description'] or ''}"

    for news_id, published, body, facts in rows:
        event = AccidentNews.model_validate(facts)

        if not body or not place_matches(event, accident["region"]):
            continue

        exact_place = event.locality and event.locality in official_place
        same_work = any(word in compact(event.evidence) for word in objects)

        if match_article(accident, published, body) or (event.kind == accident_kind(accident) and exact_place and same_work):
            matching.add(news_id)

    return next(iter(matching)) if len(matching) == 1 else None


def already_known(connection, event, article):
    day = event.accident_date
    known_news = connection.execute(
        """
        SELECT metadata->'accident_news' FROM public.source_document
        WHERE document_kind = 'NEWS_ARTICLE'
          AND metadata->'accident_news'->>'accident_date' = %s
          AND metadata->'accident_news'->>'province' = %s
        """,
        (day.isoformat(), event.province),
    ).fetchall()

    if any(possible_duplicate(event, AccidentNews.model_validate(facts)) for (facts,) in known_news):
        return True

    # 공식 사고와 같은 날·지역·유형인데 원문 근거가 부족한 후보도 독립 기사로 추가하지 않습니다.
    sirens = connection.execute(
        """
        SELECT s.accident_time, s.region, s.cause_object, s.description, t.name
        FROM public.sirens s
        LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
        WHERE s.accident_date = %s
        """,
        (day,),
    ).fetchall()

    for clock, region, cause, description, kind in sirens:
        if not place_matches(event, region):
            continue

        accident = {"accident_date": day, "accident_time": clock, "region": region, "cause_object": cause,
                    "description": description, "accident_type": kind}
        if (event.kind == accident_kind(accident)
                or match_article(accident, article["published_at"].date(), article["body_text"])):
            return True

    return False


def store_standalone_article(connection, article, event, summary):
    with connection.transaction():
        lock_articles(connection)

        if already_known(connection, event, article):
            return None

        news_id, document_id = store_article(connection, article)
        published = article["published_at"]
        saved = connection.execute(
            """
            UPDATE public.source_document d
            SET summary = COALESCE(NULLIF(btrim(d.summary), ''), %s),
                metadata = d.metadata || jsonb_build_object('accident_news', %s::jsonb),
                published_date = COALESCE(d.published_date, %s),
                published_time = COALESCE(d.published_time, %s),
                updated_at = now()
            WHERE d.document_id = %s AND NOT d.metadata ? 'accident_news'
              AND NOT EXISTS (
                  SELECT 1 FROM public.content_relation r WHERE r.related_content_id = %s
                    AND r.relation_type IN ('RELATED_NEWS', 'REPRESENTATIVE_NEWS')
              )
            """,
            (summary, Jsonb(event.model_dump(mode="json")), published.date(), published.time(), document_id, news_id),
        ).rowcount

        return news_id if saved else None


def read_candidates(articles, *, limit):
    unique = {}

    for article in sorted(articles, key=lambda row: row["published_at"], reverse=True):
        snippet = f"{article['title']} {article.get('description') or ''}"

        if not SERIOUS.search(snippet) or not WORKPLACE.search(snippet):
            continue

        try:
            url = original_url(article["url"])
            unique.setdefault(article_identity(url), {**article, "url": url})
        except ValueError:
            continue

    candidates = list(unique.values())[:limit]
    with ThreadPoolExecutor(max_workers=5) as pool:
        pages = pool.map(read_article, (article["url"] for article in candidates))

        for article, page in zip(candidates, pages, strict=True):
            if not page:
                continue

            published = article["published_at"].astimezone(SEOUL)
            body = page[1].replace("\x00", "").strip()

            if len(body) >= 40 and SERIOUS.search(body) and (page[0] is None or page[0] == published.date()):
                yield {**article, "published_at": published, "body_text": body}


def collect_standalone_news(articles, *, since, until, max_candidates, limit):
    load_dotenv(ENV_FILE)
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

    result = {"checked_bodies": 0, "confirmed": 0, "duplicates_or_sirens": 0, "saved": [], "errors": []}
    selected = []

    with psycopg.connect(database_url, connect_timeout=5, autocommit=True) as connection, \
            OpenAI(timeout=25, max_retries=1) as client:
        for article in read_candidates(articles, limit=max_candidates):
            result["checked_bodies"] += 1

            try:
                event = extract_accident(article, client=client, since=since, until=until)
            except OpenAIError as error:
                result["errors"].append({"stage": "article_facts", "error": type(error).__name__})
                break

            if event is None:
                continue

            result["confirmed"] += 1
            duplicate = next((i for i, (_, other) in enumerate(selected) if possible_duplicate(event, other)), None)

            if duplicate is None:
                selected.append((article, event))
            else:
                result["duplicates_or_sirens"] += 1

                if (bool(event.locality), len(event.evidence)) > (
                        bool(selected[duplicate][1].locality), len(selected[duplicate][1].evidence)):
                    selected[duplicate] = (article, event)

        for article, event in selected:
            if len(result["saved"]) >= limit:
                break

            if already_known(connection, event, article):
                result["duplicates_or_sirens"] += 1
                continue

            try:
                summary = summarize_article(article["title"], event.evidence, client=client)
                news_id = store_standalone_article(connection, article, event, summary)
            except (OpenAIError, ValueError, psycopg.Error) as error:
                result["errors"].append({"stage": "article_save", "error": type(error).__name__})
                continue

            if news_id is None:
                result["duplicates_or_sirens"] += 1
                continue

            result["saved"].append({
                "content_id": news_id, "title": article["title"], "url": article["url"],
                "accident_date": event.accident_date.isoformat(), "summary": summary,
            })

    return result
