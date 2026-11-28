"""사이렌과 별도로 확인한 사고 기사를 적재하고 같은 사고의 사이렌에 재사용합니다."""
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import psycopg
from dotenv import load_dotenv
from openai import ContentFilterFinishReasonError, LengthFinishReasonError, OpenAI, OpenAIError
from psycopg.types.json import Jsonb

from app.collectors.news.article import read_article
from app.news.article_kinds import is_roundup
from app.db.news.articles import NEWS_FEEDS, article_external_ids, lock_articles, store_article
from app.news.discovery import (
    SAME_ACCIDENT_DAYS, AccidentNews, extract_accident, place_matches, possible_duplicate, same_siren_accident,
    similar_kind,
)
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

    rows = connection.execute(
        """
        SELECT cd.content_id, d.published_date, d.body_text, d.metadata->'accident_news'
        FROM public.source_document d
        JOIN public.content_document cd ON cd.document_id = d.document_id AND cd.item_key = 'article'
        WHERE d.document_kind = 'NEWS_ARTICLE'
          AND (d.metadata->'accident_news'->>'accident_date')::date BETWEEN %s::date - %s AND %s::date + %s
        """,
        (accident["accident_date"], SAME_ACCIDENT_DAYS, accident["accident_date"], SAME_ACCIDENT_DAYS),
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

        # 기사를 사이렌의 대표 기사로 연결하므로 원문 대조나 읍면동·작업 단서 일치까지 요구합니다(유형은 비슷하면 허용).
        if (match_article(accident, published, body)
                or (similar_kind(event.kind, accident_kind(accident)) and exact_place and same_work)):
            matching.add(news_id)

    return next(iter(matching)) if len(matching) == 1 else None


def already_known(connection, event, article):
    day = event.accident_date
    known_news = connection.execute(
        """
        SELECT metadata->'accident_news' FROM public.source_document
        WHERE document_kind = 'NEWS_ARTICLE'
          AND (metadata->'accident_news'->>'accident_date')::date BETWEEN %s::date - %s AND %s::date + %s
          AND metadata->'accident_news'->>'province' = %s
        """,
        (day, SAME_ACCIDENT_DAYS, day, SAME_ACCIDENT_DAYS, event.province),
    ).fetchall()

    if any(possible_duplicate(event, AccidentNews.model_validate(facts)) for (facts,) in known_news):
        return True

    # 공식 사고와 같은 날(±1일)·지역·비슷한 유형인 후보는 독립 기사로 추가하지 않습니다.
    # 언론과 KOSHA의 유형 표현이 달라도(끼임↔부딪힘 등) 같은 사고로 보고, 유형이 다르면 원문 대조로 확인합니다.
    sirens = connection.execute(
        """
        SELECT s.accident_date, s.accident_time, s.region, s.cause_object, s.description, t.name
        FROM public.sirens s
        LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
        WHERE s.accident_date BETWEEN %s::date - %s AND %s::date + %s
        """,
        (day, SAME_ACCIDENT_DAYS, day, SAME_ACCIDENT_DAYS),
    ).fetchall()

    for siren_day, clock, region, cause, description, kind in sirens:
        if not place_matches(event, region or ""):
            continue

        accident = {"accident_date": siren_day, "accident_time": clock, "region": region, "cause_object": cause,
                    "description": description, "accident_type": kind}
        if (same_siren_accident(event, siren_day, region, kind)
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
            WHERE d.document_id = %s AND NOT d.metadata ? 'accident_news' AND NOT d.metadata ? 'verdict_news'
              AND NOT EXISTS (
                  SELECT 1 FROM public.content_relation r WHERE r.related_content_id = %s
                    AND r.relation_type IN ('RELATED_NEWS', 'REPRESENTATIVE_NEWS')
              )
            """,
            (summary, Jsonb(event.model_dump(mode="json")), published.date(), published.time(), document_id, news_id),
        ).rowcount

        return news_id if saved else None


def remove_saved_candidates(connection, articles):
    """본문과 요약을 저장한 기사 주소는 본문 조회 전에 제외합니다."""
    hashes = {identity: set(article_external_ids(row["url"])) for identity, row in articles.items()}
    rows = connection.execute(
        """
        SELECT d.external_id, d.source_url
        FROM public.source_document d JOIN public.source_feed f USING (feed_id)
        JOIN public.content_document cd ON cd.document_id=d.document_id AND cd.item_key='article'
        JOIN public.content c ON c.content_id=cd.content_id AND c.content_type='NEWS'
        WHERE f.code = ANY(%s) AND d.document_kind='NEWS_ARTICLE' AND d.processing_status='processed'
          AND NULLIF(btrim(d.body_text), '') IS NOT NULL AND NULLIF(btrim(d.summary), '') IS NOT NULL
          AND (d.external_id = ANY(%s) OR d.source_url = ANY(%s))
        """,
        (list(NEWS_FEEDS), sorted(set().union(*hashes.values())), [row["url"] for row in articles.values()]),
    ).fetchall()
    saved_hashes = {key for key, _ in rows}
    saved_urls = {url for _, url in rows}
    return [row for identity, row in articles.items()
            if row["url"] not in saved_urls and hashes[identity].isdisjoint(saved_hashes)]


def read_candidates(articles, *, limit, connection=None):
    unique = {}

    for article in sorted(articles, key=lambda row: row["published_at"], reverse=True):
        snippet = f"{article['title']} {article.get('description') or ''}"

        # 여러 사고를 모은 종합 기사는 한 사고의 독립 기사로 저장하지 않으므로 본문을 읽기 전에 뺍니다.
        if not SERIOUS.search(snippet) or not WORKPLACE.search(snippet) or is_roundup(article["title"]):
            continue

        try:
            url = original_url(article["url"])
            unique.setdefault(article_identity(url), {**article, "url": url})
        except ValueError:
            continue

    if not unique:
        return

    candidates = remove_saved_candidates(connection, unique) if connection is not None else list(unique.values())
    candidates = candidates[:limit]

    if not candidates:
        return

    with ThreadPoolExecutor(max_workers=5) as pool:
        pages = pool.map(read_article, (article["url"] for article in candidates))

        for article, page in zip(candidates, pages, strict=True):
            if not page:
                continue

            published = article["published_at"].astimezone(SEOUL)
            original = page[0].date() if isinstance(page[0], datetime) else page[0]
            body = page[1].replace("\x00", "").strip()

            if len(body) >= 40 and SERIOUS.search(body) and (original is None or original == published.date()):
                yield {**article, "published_at": published, "body_text": body}


def collect_standalone_news(articles, *, since, until, max_candidates, limit):
    load_dotenv(ENV_FILE)
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

    result = {"checked_bodies": 0, "confirmed": 0, "duplicates_or_sirens": 0, "saved": [], "skipped": [], "errors": []}
    selected = []

    with psycopg.connect(database_url, connect_timeout=5, autocommit=True) as connection, \
            OpenAI(timeout=25, max_retries=1) as client:
        for article in read_candidates(articles, limit=max_candidates, connection=connection):
            result["checked_bodies"] += 1

            try:
                event = extract_accident(article, client=client, since=since, until=until)
            except (ContentFilterFinishReasonError, LengthFinishReasonError) as error:
                # 사망사고 기사 한 건이 콘텐츠 필터·출력 한도에 걸린 것이므로 그 기사만 건너뛰고 다음 후보를 봅니다.
                result["skipped"].append({"stage": "article_facts", "url": article["url"], "error": type(error).__name__})
                continue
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
