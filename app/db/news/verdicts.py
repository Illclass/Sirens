"""송치·기소·판결 기사를 적재하고, 기사에 적힌 원래 사고로 사이렌·사고 기사에 거꾸로 연결합니다(ERD 변경 없음).

- 기사: 기존 뉴스 적재(store_article) 그대로 NEWS 콘텐츠로 넣고, 처분 내용은 source_document.metadata->'verdict_news'에 둡니다.
- 중복: 같은 회사·단계·처분일 사건은 한 건만 저장합니다. 이미 저장한 사건의 후속 보도 제목은 본문을 읽기 전에 거릅니다.
- 연결: content_relation(source=사고 콘텐츠, related=판결 기사, relation_type='VERDICT_NEWS').
  사고일을 알면 ±1일·같은 광역·시군구·비슷한 재해유형, 월만 알면 같은 달·지역·유형 후보가 딱 하나일 때만 연결합니다.
"""
import os
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import psycopg
from dotenv import load_dotenv
from openai import ContentFilterFinishReasonError, LengthFinishReasonError, OpenAI, OpenAIError
from psycopg.types.json import Jsonb

from app.collectors.news.article import read_article
from app.db.news.articles import lock_articles, store_article
from app.db.news.standalone import remove_saved_candidates
from app.news.article_kinds import is_roundup
from app.news.discovery import SAME_ACCIDENT_DAYS, municipality_name, place_matches, similar_kind
from app.news.siren import SEOUL, article_identity, original_url
from app.news.verdicts import (
    VerdictNews, candidate_title, extract_verdict, known_case_in_title, same_case, verdict_summary,
)
from app.paths import ENV_FILE


RELATION = "VERDICT_NEWS"


def known_cases(connection):
    """저장된 처분 사건 목록: [(회사, 단계, 처분일)]."""

    rows = connection.execute(
        """
        SELECT metadata->'verdict_news'->>'company', metadata->'verdict_news'->>'stage',
               COALESCE((metadata->'verdict_news'->>'decision_date')::date, published_date)
        FROM public.source_document WHERE document_kind = 'NEWS_ARTICLE' AND metadata ? 'verdict_news'
        """
    ).fetchall()
    return [tuple(row) for row in rows]


def store_verdict(connection, article, verdict):
    """처분 기사를 저장합니다. 같은 사건이 이미 있으면 저장하지 않고 None을 돌려줍니다."""

    with connection.transaction():
        lock_articles(connection)
        key = (verdict.company, verdict.stage, verdict.decision_date or article["published_at"].date())

        if any(same_case(key, case) for case in known_cases(connection)):
            return None

        news_id, document_id = store_article(connection, article)
        published = article["published_at"]
        saved = connection.execute(
            """
            UPDATE public.source_document d
            SET summary = COALESCE(NULLIF(btrim(d.summary), ''), %s),
                metadata = d.metadata || jsonb_build_object('verdict_news', %s::jsonb),
                published_date = COALESCE(d.published_date, %s),
                published_time = COALESCE(d.published_time, %s),
                updated_at = now()
            WHERE d.document_id = %s AND NOT d.metadata ? 'verdict_news' AND NOT d.metadata ? 'accident_news'
            """,
            (verdict_summary(verdict), Jsonb(verdict.model_dump(mode="json")), published.date(), published.time(),
             document_id),
        ).rowcount

        return news_id if saved else None


def _siren_candidates(connection, accident):
    if accident.accident_date:
        rows = connection.execute(
            """
            SELECT s.content_id, s.region, t.name FROM public.sirens s
            LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
            WHERE s.accident_date BETWEEN %s::date - %s AND %s::date + %s
            """,
            (accident.accident_date, SAME_ACCIDENT_DAYS, accident.accident_date, SAME_ACCIDENT_DAYS),
        ).fetchall()
    else:
        rows = connection.execute(
            """
            SELECT s.content_id, s.region, t.name FROM public.sirens s
            LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
            WHERE to_char(s.accident_date, 'YYYY-MM') = %s
            """,
            (accident.accident_month,),
        ).fetchall()

    event = SimpleNamespace(province=accident.province, municipality=accident.municipality)
    return [content_id for content_id, region, kind in rows
            if place_matches(event, region or "") and (accident.kind is None or similar_kind(accident.kind, kind))]


def _news_candidates(connection, accident):
    if accident.accident_date:
        condition, value = ("(d.metadata->'accident_news'->>'accident_date')::date BETWEEN %s::date - 1 AND %s::date + 1",
                            (accident.accident_date, accident.accident_date))
    else:
        condition, value = "left(d.metadata->'accident_news'->>'accident_date', 7) = %s", (accident.accident_month,)

    rows = connection.execute(
        f"""
        SELECT cd.content_id, d.metadata->'accident_news'->>'province', d.metadata->'accident_news'->>'municipality',
               d.metadata->'accident_news'->>'kind'
        FROM public.source_document d
        JOIN public.content_document cd ON cd.document_id = d.document_id AND cd.item_key = 'article'
        WHERE d.document_kind = 'NEWS_ARTICLE' AND d.metadata ? 'accident_news' AND {condition}
        """,
        value,
    ).fetchall()
    return [content_id for content_id, province, municipality, kind in rows
            if province == accident.province and municipality_name(municipality or "") == municipality_name(accident.municipality)
            and (accident.kind is None or similar_kind(accident.kind, kind))]


def matching_accidents(connection, accident):
    """처분 기사의 원래 사고와 맞는 사이렌·사고 기사 콘텐츠 ID. 월만 알면 후보가 하나일 때만 돌려줍니다."""

    if not (accident.province and accident.municipality) or not (accident.accident_date or accident.accident_month):
        return []

    if not accident.accident_date and not accident.kind:
        return []

    found = _siren_candidates(connection, accident) + _news_candidates(connection, accident)

    if not accident.accident_date and len(found) != 1:
        return []

    return found


def link_verdicts(connection):
    """저장된 모든 처분 기사를 원래 사고에 연결합니다(이미 있는 연결은 그대로, 여러 번 실행해도 같은 결과)."""

    rows = connection.execute(
        """
        SELECT cd.content_id, d.metadata->'verdict_news'
        FROM public.source_document d
        JOIN public.content_document cd ON cd.document_id = d.document_id AND cd.item_key = 'article'
        WHERE d.document_kind = 'NEWS_ARTICLE' AND d.metadata ? 'verdict_news'
        """
    ).fetchall()
    linked = 0

    for news_id, facts in rows:
        verdict = VerdictNews.model_validate(facts)

        for accident in verdict.accidents:
            for content_id in matching_accidents(connection, accident):
                linked += connection.execute(
                    """
                    INSERT INTO public.content_relation (source_content_id, related_content_id, relation_type)
                    VALUES (%s, %s, %s) ON CONFLICT (source_content_id, related_content_id) DO NOTHING
                    """,
                    (content_id, news_id, RELATION),
                ).rowcount

    return {"verdicts": len(rows), "new_links": linked}


def read_verdict_candidates(articles, *, limit, cases, connection=None):
    """처분 기사 후보의 본문을 읽습니다. 종합 기사와 이미 저장한 사건의 후속 보도는 본문을 읽기 전에 뺍니다."""

    unique = {}

    for article in sorted(articles, key=lambda row: row["published_at"], reverse=True):
        title = article["title"]
        published = article["published_at"].astimezone(SEOUL).date()

        if (not candidate_title(title, article.get("description") or "") or is_roundup(title)
                or known_case_in_title(title, published, cases)):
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

    workers = 5

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for offset in range(0, len(candidates), workers):
            batch = candidates[offset:offset + workers]
            pages = pool.map(read_article, (item["url"] for item in batch))

            for article, page in zip(batch, pages, strict=True):
                if not page:
                    continue

                body = page[1].replace("\x00", "").strip()

                if len(body) >= 80:
                    yield {**article, "published_at": article["published_at"].astimezone(SEOUL), "body_text": body}


def collect_verdict_news(articles, *, max_candidates=80, limit=15):
    """검색 결과에서 처분 기사를 골라 저장하고 사고에 연결합니다.

    출력: {"checked_bodies", "confirmed", "duplicates", "saved": [...], "links": {...}, "skipped", "errors"}
    """

    load_dotenv(ENV_FILE)
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError("DATABASE_URL이 설정되지 않았습니다.")

    result = {"checked_bodies": 0, "confirmed": 0, "duplicates": 0, "saved": [], "skipped": [], "errors": []}

    with psycopg.connect(database_url, connect_timeout=5, autocommit=True) as connection, \
            OpenAI(timeout=25, max_retries=1) as client:
        cases = known_cases(connection)

        for article in read_verdict_candidates(articles, limit=max_candidates, cases=cases, connection=connection):
            published = article["published_at"].date()

            # 같은 실행에서 앞서 저장한 사건의 다른 보도도 본문 확인 없이 건너뜁니다.
            if known_case_in_title(article["title"], published, cases):
                result["duplicates"] += 1
                continue

            result["checked_bodies"] += 1

            try:
                verdict = extract_verdict(article, client=client)
            except (ContentFilterFinishReasonError, LengthFinishReasonError) as error:
                result["skipped"].append({"stage": "verdict_facts", "url": article["url"], "error": type(error).__name__})
                continue
            except OpenAIError as error:
                result["errors"].append({"stage": "verdict_facts", "error": type(error).__name__})
                break

            if verdict is None:
                continue

            result["confirmed"] += 1
            key = (verdict.company, verdict.stage, verdict.decision_date or published)

            if any(same_case(key, case) for case in cases):
                result["duplicates"] += 1
                continue

            try:
                news_id = store_verdict(connection, article, verdict)
            except (ValueError, psycopg.Error) as error:
                result["errors"].append({"stage": "verdict_save", "error": type(error).__name__})
                continue

            if news_id is None:
                result["duplicates"] += 1
                continue

            cases.append(key)
            result["saved"].append({"content_id": news_id, "title": article["title"], "url": article["url"],
                                    "summary": verdict_summary(verdict)})

            if len(result["saved"]) >= limit:
                break

        try:
            result["links"] = link_verdicts(connection)
        except psycopg.Error as error:
            result["errors"].append({"stage": "verdict_link", "error": type(error).__name__})

    return result
