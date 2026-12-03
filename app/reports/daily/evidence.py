"""PostgreSQL에서 리포트 근거를 읽고 담당 분야 배정을 제안합니다."""
import json
import re
from collections import defaultdict
from pathlib import Path

from psycopg.rows import dict_row

from app.news.article_kinds import is_roundup
from app.news.discovery import SAME_ACCIDENT_DAYS, AccidentNews, same_siren_accident
from app.news.pipeline import VERIFIED_RELATIONS
from app.news.siren import accident_clues
from app.news.verdicts import COURT_STAGES
from app.reports.daily.law_references import law_mentions, read_articles, read_siren_law_links
from app.reports.daily.similar_accidents import read_similar_accidents


ROUTING_PATH = Path(__file__).parent.parent / "routing.json"
SIREN_FEED = "KOSHA_SIRENS"
NEWS_FEEDS = ("NAVER_NEWS", "WEB_NEWS")
OFFICIAL_FEEDS = (
    "MOEL_PRESS", "MOEL_REVISION", "MOEL_LAWMAKING", "MOEL_INSTRUCTION",
    "MOEL_ACCIDENT_INVESTIGATION",
)
# 송치·기소·판결 기사(metadata.verdict_news)는 같은 뉴스 피드라도 리포트에서 따로 다루도록 이 이름으로 구분합니다.
VERDICT_FEED = "NEWS_VERDICT"
SOURCE_RULES = {SIREN_FEED: "NEWS-SI", "MOEL_ACCIDENT_INVESTIGATION": "NEWS-AC",
                **dict.fromkeys(NEWS_FEEDS, "NEWS-AC")}
SOURCE_ONLY_RULES = {*SOURCE_RULES.values(), "NEWS-VD"}
# 사이렌 다시 읽기 신호(siren_signal)를 찾을 관련 기사 앞부분 길이와, 검토 후보가 아니라 참조로 붙는 배정 근거.
NEWS_LEAD_CHARS = 800
SENTENCE_MARKS = ("다.", ". ", "\n")
REFERENCE_BASES = ("related_work", "siren_signal", "early_stage")
FINDING_TERMS = ("주요 위반사항", "주요 지적사항", "산업안전 분야 감독 결과", "미수검", "미설치", "미접지", "미실시")
# 띄어쓰기를 지우고 비교하므로 '산업안전 대응'·'안전대책'이 보호구 '안전대'로, '명예산업안전감독관'이 '예산'·'산업안전감독'으로
# 잡힙니다. 키워드를 품은 다른 낱말은 먼저 지웁니다.
LONGER_WORDS = {"안전대": ("안전대책", "안전대응", "안전대회", "안전대진단", "안전대상", "안전대비", "안전대표"),
                "예산": ("명예산업",), "산업안전감독": ("명예산업안전감독관",)}
NEWS_EVENT = re.compile(r"[①②③④⑤⑥⑦⑧⑨⑩]\s*(\d{1,2})\.(\d{1,2})\.\s*(\d{1,2}:\d{2})")


def load_routing(path=ROUTING_PATH):
    config = json.loads(path.read_text(encoding="utf-8"))
    domains = config["domains"]

    for code, rule in config["rules"].items():
        primary = rule["primary"]
        references = rule["references"]

        if primary in references or {primary, *references} - domains.keys():
            raise ValueError(f"배정 규칙의 담당 코드가 잘못되었습니다. ({code})")

    return config


def _read_sources(cur, start, end, as_of, deadline_offsets):
    cur.execute(
        """
        SELECT f.code AS feed, d.document_id, d.external_id, d.title, d.document_kind,
               d.source_url, d.published_date, d.fetched_at, d.body_text, d.processing_status,
               cd.content_id, n.notice_kind, n.notice_number, n.announced_on,
               n.opinion_end_date, n.opinion_submission_url, n.purpose, n.major_changes,
               d.metadata->'opinion_deadline_sources' AS deadline_sources,
               d.metadata->>'opinion_deadline_time' AS deadline_time,
               COALESCE(n.opinion_end_date >= %(as_of)s
                   AND (n.opinion_start_date IS NULL OR n.opinion_start_date <= %(as_of)s), false)
                   AS deadline_not_elapsed
        FROM public.source_document d
        JOIN public.source_feed f USING (feed_id)
        LEFT JOIN public.content_document cd
               ON cd.document_id = d.document_id AND cd.item_key = d.external_id
        LEFT JOIN public.legal_notices n ON n.content_id = cd.content_id
        WHERE f.code = ANY(%(feeds)s)
          AND d.processing_status IN ('processed', 'partial')
          AND (d.published_date IS NULL OR d.published_date <= %(as_of)s)
          AND (d.published_date BETWEEN %(start)s AND %(end)s OR (
              n.opinion_end_date >= %(as_of)s
              AND (n.opinion_start_date IS NULL OR n.opinion_start_date <= %(as_of)s)
              AND COALESCE(n.announced_on, d.published_date) <= %(as_of)s
              AND (%(deadline_offsets)s::integer[] IS NULL
                   OR n.opinion_end_date - %(as_of)s = ANY(%(deadline_offsets)s::integer[]))
          ))
        ORDER BY d.published_date DESC NULLS LAST, d.document_id
        """,
        {"feeds": list(OFFICIAL_FEEDS), "start": start, "end": end, "as_of": as_of,
         "deadline_offsets": deadline_offsets},
    )
    official = cur.fetchall()
    official.extend(_read_standalone_sources(cur, start, end))
    official.extend(_read_verdict_sources(cur, start, end))
    cur.execute(
        """
        SELECT 'KOSHA_SIRENS' AS feed, s.id AS siren_id, s.content_id, s.title,
               board.news_date AS published_date, s.published_date AS card_published_date,
               s.accident_date, s.accident_time, s.region, s.industry,
               s.cause_object, t.name AS accident_type, s.description, s.prevention_measures,
               COALESCE(s.source_image_url, d.source_url) AS source_url, s.source_image_url,
               d.document_id, d.external_id, d.document_kind, d.fetched_at, d.processing_status
        FROM public.sirens s
        LEFT JOIN public.content c ON c.content_id = s.content_id
        LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
        CROSS JOIN LATERAL (
            SELECT COALESCE((c.content_date AT TIME ZONE 'Asia/Seoul')::date, s.published_date) AS news_date
        ) board
        LEFT JOIN LATERAL (
            SELECT d.*
            FROM public.content_document cd
            JOIN public.source_document d USING (document_id)
            JOIN public.source_feed f USING (feed_id)
            WHERE cd.content_id = s.content_id AND f.code = 'KOSHA_SIRENS'
            ORDER BY EXISTS (
                SELECT 1 FROM public.document_chunks ch
                WHERE ch.document_id = d.document_id AND ch.content_id = s.content_id AND ch.is_current
            ) DESC, (d.document_kind = 'SIREN_POST') DESC, d.document_id
            LIMIT 1
        ) d ON true
        WHERE board.news_date BETWEEN %s AND %s
        ORDER BY board.news_date DESC, s.id
        """,
        (start, end),
    )
    return official, cur.fetchall()


def _read_verdict_sources(cur, start, end):
    """기간에 보도된 송치·기소·판결 기사와, 그 기사가 연결된 원래 사고(사이렌·사고 기사)를 읽습니다.

    본문 대신 추출한 처분 요약과 원문 대목, 연결된 사고 설명을 근거 본문으로 씁니다(모두 저장된 원문에서 온 값).
    """

    cur.execute(
        """
        SELECT %s AS feed, d.document_id, d.external_id, d.title, d.document_kind, d.source_url, d.published_date,
               d.fetched_at, d.processing_status, cd.content_id, d.summary, d.metadata->'verdict_news' AS verdict_news,
               COALESCE((
                   SELECT jsonb_agg(jsonb_build_object(
                       'kind', CASE WHEN s.id IS NULL THEN 'news' ELSE 'siren' END,
                       'accident_date', COALESCE(s.accident_date::text, a.metadata->'accident_news'->>'accident_date'),
                       'region', COALESCE(s.region, concat_ws(' ', a.metadata->'accident_news'->>'province',
                                                              a.metadata->'accident_news'->>'municipality')),
                       'text', left(COALESCE(s.description, a.summary, a.title), 200)) ORDER BY r.source_content_id)
                   FROM public.content_relation r
                   LEFT JOIN public.sirens s ON s.content_id = r.source_content_id
                   LEFT JOIN public.content_document acd ON acd.content_id = r.source_content_id AND acd.item_key = 'article'
                   LEFT JOIN public.source_document a ON a.document_id = acd.document_id
                   WHERE r.related_content_id = cd.content_id AND r.relation_type = 'VERDICT_NEWS'
               ), '[]'::jsonb) AS verdict_accidents
        FROM public.source_document d
        JOIN public.source_feed f USING (feed_id)
        JOIN public.content_document cd ON cd.document_id = d.document_id AND cd.item_key = 'article'
        WHERE f.code = ANY(%s) AND d.document_kind = 'NEWS_ARTICLE'
          AND d.processing_status = 'processed' AND d.metadata ? 'verdict_news'
          AND d.published_date BETWEEN %s AND %s
        ORDER BY d.published_date DESC, d.document_id
        """,
        (VERDICT_FEED, list(NEWS_FEEDS), start, end),
    )
    rows = []

    for row in cur.fetchall():
        verdict = row["verdict_news"]
        # 사고일·지역이 없는 연결도 있어 값이 있는 것만 이어 붙입니다('None' 문자열이 근거에 섞이지 않게).
        linked = ["연결된 원래 사고: " + " · ".join(filter(None, (
                      " ".join(filter(None, (item.get("accident_date"), item.get("region")))), item.get("text"))))
                  for item in row["verdict_accidents"]]
        rows.append({**row, "body_text": "\n".join([row.pop("summary") or "", verdict["evidence"], *linked]).strip()})

    return rows


def _read_standalone_sources(cur, start, end):
    """언론 보도 이후 같은 사고의 사이렌이 공개되면 기사 근거를 사이렌 쪽에 붙입니다."""
    cur.execute(
        """
        SELECT f.code AS feed, d.document_id, d.external_id, d.title, d.document_kind,
               d.source_url, d.published_date, d.fetched_at, d.processing_status, cd.content_id,
               (d.metadata->'accident_news'->>'accident_date')::date AS accident_date,
               d.metadata->'accident_news'->>'evidence' AS body_text,
               d.metadata->'accident_news' AS accident_news
        FROM public.source_document d
        JOIN public.source_feed f USING (feed_id)
        JOIN public.content_document cd ON cd.document_id = d.document_id AND cd.item_key = 'article'
        WHERE f.code = ANY(%s) AND d.document_kind = 'NEWS_ARTICLE'
          AND d.processing_status = 'processed' AND d.metadata ? 'accident_news'
          AND d.published_date BETWEEN %s AND %s
          AND NOT EXISTS (
              SELECT 1 FROM public.content_relation r JOIN public.sirens s ON s.content_id = r.source_content_id
              LEFT JOIN public.content c ON c.content_id = s.content_id
              WHERE r.related_content_id = cd.content_id AND r.relation_type = ANY(%s)
                AND COALESCE((c.content_date AT TIME ZONE 'Asia/Seoul')::date, s.published_date) <= %s
          )
        ORDER BY d.published_date DESC, d.document_id
        """,
        (list(NEWS_FEEDS), start, end, sorted(VERIFIED_RELATIONS), end),
    )
    # 여러 사고를 모은 종합 기사는 한 사고의 근거가 아니므로 이미 저장돼 있어도 싣지 않습니다.
    rows = [row for row in cur.fetchall() if not is_roundup(row["title"])]

    if not rows:
        return rows

    # 사이렌에 연결되지 않았어도 같은 사고의 사이렌이 이미 공개됐으면 기사를 따로 싣지 않습니다(같은 사고 중복 방지).
    days = [row["accident_date"] for row in rows]
    cur.execute(
        """
        SELECT s.accident_date, s.region, t.name AS kind
        FROM public.sirens s LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
        LEFT JOIN public.content c ON c.content_id = s.content_id
        WHERE COALESCE((c.content_date AT TIME ZONE 'Asia/Seoul')::date, s.published_date) <= %s
          AND s.accident_date BETWEEN %s::date - %s AND %s::date + %s
        """,
        (end, min(days), SAME_ACCIDENT_DAYS, max(days), SAME_ACCIDENT_DAYS),
    )
    sirens = cur.fetchall()
    kept = []

    for row in rows:
        event = AccidentNews.model_validate(row.pop("accident_news"))

        if not any(same_siren_accident(event, siren["accident_date"], siren["region"], siren["kind"]) for siren in sirens):
            # 기사에서 뽑은 재해유형을 남겨 분야 신호(질식·중독 → M4)와 과거 리포트 조회에 씁니다.
            kept.append({**row, "accident_type": event.kind})

    return kept


def _matched_standalone_news(cur, sirens):
    """리포트의 사이렌과 같은 사고로 판정되는 독립 기사를 사이렌별 관련 보도로 돌려줍니다(DB는 읽기만 함).

    독립 기사는 보통 사이렌보다 먼저 보도되므로 게시일이 아니라 사고일(±1일)로 찾고, 사고일·시군구·비슷한
    재해유형(same_siren_accident)이 맞는 기사를 붙입니다. 이미 그 사이렌에 연결된 기사와 종합 기사는 제외합니다.
    출력: {사이렌 content_id: [{"relation_type", "document_id", "title", "source_url", "feed"}]}
    """

    days = [siren["accident_date"] for siren in sirens if siren["accident_date"]]

    if not days:
        return {}

    cur.execute(
        """
        SELECT f.code AS feed, d.document_id, d.title, d.source_url, cd.content_id,
               d.metadata->'accident_news' AS accident_news
        FROM public.source_document d
        JOIN public.source_feed f USING (feed_id)
        JOIN public.content_document cd ON cd.document_id = d.document_id AND cd.item_key = 'article'
        WHERE f.code = ANY(%s) AND d.document_kind = 'NEWS_ARTICLE' AND d.metadata ? 'accident_news'
          AND (d.metadata->'accident_news'->>'accident_date')::date BETWEEN %s::date - %s AND %s::date + %s
        ORDER BY d.published_date, d.document_id
        """,
        (list(NEWS_FEEDS), min(days), SAME_ACCIDENT_DAYS, max(days), SAME_ACCIDENT_DAYS),
    )
    matched = defaultdict(list)

    for row in cur.fetchall():
        if is_roundup(row["title"]):
            continue

        event = AccidentNews.model_validate(row["accident_news"])

        for siren in sirens:
            if same_siren_accident(event, siren["accident_date"], siren["region"], siren["accident_type"]):
                matched[siren["content_id"]].append({
                    "relation_type": "RELATED_NEWS", "document_id": row["document_id"], "title": row["title"],
                    "source_url": row["source_url"], "feed": row["feed"],
                })

    return matched


def _read_support(cur, official, sirens, *, include_news_body):
    document_ids = [item["document_id"] for item in official + sirens if item["document_id"] is not None]
    cur.execute(
        """
        SELECT c.document_id, c.content_id, c.chunk_id, c.attachment_id, c.page_start, c.page_end,
               a.source_url AS attachment_url, c.source_sha256, c.chunk_text
        FROM public.document_chunks c
        LEFT JOIN public.document_attachment a
               ON a.attachment_id = c.attachment_id AND a.document_id = c.document_id
        WHERE c.document_id = ANY(%s::bigint[]) AND c.is_current
        ORDER BY c.document_id, c.chunk_index, c.chunk_id
        """,
        (document_ids,),
    )
    chunks_by_document = defaultdict(list)

    for chunk in cur.fetchall():
        chunks_by_document[chunk["document_id"]].append(chunk)

    cur.execute(
        """
        SELECT r.source_content_id, r.relation_type, d.document_id, d.title, d.source_url, f.code AS feed,
               CASE WHEN %s AND r.relation_type = 'REPRESENTATIVE_NEWS' THEN d.body_text END AS body_text,
               left(d.body_text, %s) AS lead
        FROM public.content_relation r
        JOIN public.content_document cd ON cd.content_id = r.related_content_id AND cd.item_key = 'article'
        JOIN public.source_document d ON d.document_id = cd.document_id
        JOIN public.source_feed f ON f.feed_id = d.feed_id
        WHERE r.source_content_id = ANY(%s::bigint[]) AND r.relation_type = ANY(%s)
          AND f.code = ANY(%s) AND d.document_kind = 'NEWS_ARTICLE'
        ORDER BY r.source_content_id, (r.relation_type = 'REPRESENTATIVE_NEWS') DESC, d.document_id
        """,
        (include_news_body, NEWS_LEAD_CHARS, [item["content_id"] for item in sirens], sorted(VERIFIED_RELATIONS),
         list(NEWS_FEEDS)),
    )
    news_by_content = defaultdict(list)
    sirens_by_content = {item["content_id"]: item for item in sirens}

    for article in cur.fetchall():
        body = article.pop("body_text")
        content_id = article.pop("source_content_id")

        if is_roundup(article["title"]):
            # 예전에 검증돼 연결된 종합 기사(예: '오늘의 안전 상황')는 관련 보도로 보여주지 않습니다.
            continue

        if body and body.strip():
            excerpt = _news_excerpt(sirens_by_content[content_id], body)

            if excerpt:
                article["body_excerpt"] = excerpt

        news_by_content[content_id].append(article)

    return chunks_by_document, news_by_content


def _compact(text):
    return re.sub(r"[\s·ㆍ]", "", text)


def _contains(text, term):
    if term.isascii():
        return re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", text, re.IGNORECASE) is not None

    compact = _compact(text)

    for word in LONGER_WORDS.get(term, ()):
        compact = compact.replace(word, "")

    return _compact(term) in compact


def _related_matches(source, rules, codes):
    """설계의 '관련 업무 담당자' 참조입니다.

    배정된 규칙에 additional_references가 있으면(정부 정책·감독, 사고사례), 제목·본문·예고 상세·사고 설명에서
    다른 규칙의 키워드가 서로 다른 2개 이상 나올 때 그 규칙의 주 담당 분야를 참조로 붙입니다.
    출력: [{"code", "basis": "related_work", "keywords"}]
    """

    if not any(rules[code].get("additional_references") for code in codes):
        return []

    parts = [source.get(key) for key in ("title", "purpose", "major_changes", "body_text", "description")]
    text = " ".join(part for part in [*parts, *(source.get("prevention_measures") or [])] if isinstance(part, str))
    assigned = {rules[code]["primary"] for code in codes} | {domain for code in codes for domain in rules[code]["references"]}
    related = []

    for code, rule in rules.items():
        if code in codes or rule.get("base_rule") or rule["primary"] in assigned:
            continue

        hits = [term for term in rule.get("match_terms", rule["keywords"]) if _contains(text, term)]

        if len(hits) >= 2:
            related.append({"code": code, "basis": "related_work", "keywords": hits})
            assigned.add(rule["primary"])

    return related


def _match_routes(source, rules):
    forced = SOURCE_RULES.get(source["feed"])

    if source["feed"] == VERDICT_FEED:
        # 1심 이상 판결만 M1 주 담당입니다. 송치·기소·구형은 아직 처벌 결과가 없어 담당자 리포트에 싣지 않습니다(전사 브리핑만).
        if source["verdict_news"]["stage"] in COURT_STAGES:
            return ["NEWS-VD"], [{"code": "NEWS-VD", "basis": "source", "keywords": []}]

        return [], [{"code": "NEWS-VD", "basis": "early_stage", "keywords": []}]

    if forced:
        # 사이렌은 설계대로 M5 주 담당·M6 참조(NEWS-SI)입니다. 관련 기사가 있어도 M6 주 담당으로 올리지 않습니다.
        codes = [forced]
        matches = [{"code": forced, "basis": "source", "keywords": []}]
        return codes, matches + _related_matches(source, rules, codes)

    title = source["title"] or ""
    details = " ".join(source.get(key) or "" for key in ("purpose", "major_changes"))
    matches = []

    for code, rule in rules.items():
        if code in SOURCE_ONLY_RULES:
            # 사이렌·사고 기사·판결 규칙은 출처로만 정해집니다. '중대재해처벌법' 같은 단어로 법령 문서에 걸리지 않게 합니다.
            continue

        terms = rule.get("match_terms", rule["keywords"])
        title_hits = [term for term in terms if _contains(title, term)]

        excluded = any(_contains(title, term) for term in rule.get("title_exclude_terms", ()))

        if not title_hits and rule.get("title_all_terms") and not excluded:
            # 제목에 묶음마다 한 단어씩 모두 있어야 합니다(예: 안전 + 우수사례). 일반 우수사례·시상은 제외됩니다.
            # title_exclude_terms가 제목에 있으면 이 묶음 조건으로는 잡지 않습니다(예: '정부 예산안'은 회사 예산이 아님).
            group_hits = [next((term for term in group if _contains(title, term)), None) for group in rule["title_all_terms"]]
            title_hits = group_hits if all(group_hits) else []

        detail_hits = [term for term in terms if _contains(details, term)]

        if len(detail_hits) < 2:
            # 예고 상세의 단어 하나로는 업무 관련성을 판단하지 않습니다. 서로 다른 키워드 2개 이상일 때만 인정합니다.
            detail_hits = []

        review_hits = [term for term in rule.get("review_terms", ()) if _contains(title, term) or _contains(details, term)]

        for basis, hits in (("title", title_hits), ("notice_details", detail_hits), ("review_hint", review_hits)):
            if hits:
                matches.append({"code": code, "basis": basis, "keywords": hits})
                break

    by_title = [match["code"] for match in matches if match["basis"] == "title"]
    base = [code for code in by_title if rules[code].get("base_rule")]
    topical = [code for code in by_title if code not in base]
    # 제목에서 여러 업무가 잡히거나 예고 상세에만 근거가 있으면 검토 대상으로 둡니다.
    codes = topical if len(topical) == 1 else []

    if base:
        # 산업안전 법령 제·개정은 M2에 기본 배정하고, 예고 상세의 주제(키워드 2개 이상)에 맞는 분야에도 배정합니다.
        by_detail = [match["code"] for match in matches if match["basis"] == "notice_details"]
        codes = base + codes + [code for code in by_detail if code not in codes]

    if not codes and not by_title:
        # 제목에서 업무가 잡히지 않은 정부 발표(고용노동부 보도자료 등)는 제목에 안전보건 단어가 있으면
        # 정부·공단 동향 담당(feed_default 규칙)에 배정합니다. 제목에 여러 업무가 잡힌 검토 대상은 그대로 둡니다.
        for code, rule in rules.items():
            default = rule.get("feed_default")
            hits = [term for term in (default or {}).get("title_terms", ()) if _contains(title, term)]

            if default and source["feed"] in default["feeds"] and hits:
                codes = [code]
                matches.append({"code": code, "basis": "feed_default", "keywords": hits})
                break

    if codes:
        # 다른 업무로 배정된 정부 점검·지도·입법예고 소식은 정책 동향 담당(reference_title_terms 규칙)을 참조로 붙입니다.
        assigned = {rules[code]["primary"] for code in codes} | {domain for code in codes for domain in rules[code]["references"]}

        for code, rule in rules.items():
            hits = [term for term in rule.get("reference_title_terms", ()) if _contains(title, term)]

            if hits and rule["primary"] not in assigned:
                matches.append({"code": code, "basis": "related_work", "keywords": hits})
                assigned.add(rule["primary"])

    return codes, matches + _related_matches(source, rules, codes)


def _sentence_at(text, match, limit=240):
    """신호 단어가 든 문장을 원문 그대로 돌려줍니다(리포트 작성 단계에서 인용 근거로 씁니다)."""

    starts = [position + len(mark) for mark in SENTENCE_MARKS if (position := text.rfind(mark, 0, match.start())) >= 0]
    ends = [position + len(mark) for mark in SENTENCE_MARKS if (position := text.find(mark, match.end())) >= 0]
    start, end = max(starts, default=0), min(ends, default=len(text))

    if end - start > limit:
        start, end = max(start, match.start() - limit // 2), min(end, match.end() + limit // 2)

    return " ".join(text[start:end].split())


def _siren_signals(source, related_news, rules, codes, *, own_label="사이렌 사고 설명", type_label="사이렌 재해유형"):
    """사고(사이렌 또는 독립 사고 기사)를 다른 분야 시각으로 다시 읽어, 신호가 있으면 그 분야를 참조로 붙입니다.

    배정 규칙의 siren_signal(pattern, accident_types)을 사이렌 재해유형·사고 설명과 검증된 관련 기사의 제목·앞부분
    (NEWS_LEAD_CHARS자)에서 찾습니다. 기사 뒤쪽은 다른 기사 목록·법 조문 설명이 섞여 오탐이 많아 보지 않습니다.
    예: 기사에 '하청업체 소속 노동자' → M3(도급·관계수급사), 재해유형 '질식' → M4(산업보건).
    출력: [{"code", "basis": "siren_signal", "signal", "keywords", "source", "quote"}] (근거 문장과 출처를 남김)
    """

    assigned = {rules[code]["primary"] for code in codes} | {domain for code in codes for domain in rules[code]["references"]}
    texts = [(own_label, source.get("description") or "")]
    texts += [(f"관련 기사 document:{article['document_id']}", f"{article.get('title') or ''} {article.get('lead') or ''}")
              for article in related_news]
    found = []

    for code, rule in rules.items():
        signal = rule.get("siren_signal")

        if not signal or rule["primary"] in assigned:
            continue

        if source.get("accident_type") in signal.get("accident_types", []):
            found.append({"code": code, "basis": "siren_signal", "signal": signal["name"],
                          "keywords": [source["accident_type"]], "source": type_label, "quote": source["accident_type"]})
            assigned.add(rule["primary"])
            continue

        for origin, text in texts:
            match = re.search(signal["pattern"], text)

            if match:
                quote = _sentence_at(text, match)
                found.append({"code": code, "basis": "siren_signal", "signal": signal["name"],
                              "keywords": [match.group(0)], "source": origin, "quote": quote})
                assigned.add(rule["primary"])
                break

    return found


def _finding_terms(source):
    title = source.get("title") or ""

    if (source.get("feed") == "MOEL_PRESS" and any(word in title for word in ("감독", "점검"))
            and any(word in title for word in ("결과", "적발"))):
        return FINDING_TERMS

    return ()


def _support_for(source, chunks, terms):
    associated = [
        chunk for chunk in chunks
        if chunk["content_id"] is None or chunk["content_id"] == source["content_id"]
    ]
    findings = _finding_terms(source)
    ranked = sorted(associated, key=lambda chunk: (
        -sum(_contains(chunk["chunk_text"], term) for term in findings),
        -sum(_contains(chunk["chunk_text"], term) for term in terms),
    ))
    references = []

    for chunk in ranked[:3]:
        references.append({
            **{key: value for key, value in chunk.items() if key != "chunk_text"},
            "excerpt": _excerpt(chunk["chunk_text"], terms, focus=findings),
        })

    return references


def _excerpt(text, terms=(), *, focus=(), limit=560):
    text = " ".join(text.split())

    if len(text) <= limit:
        return text

    folded = text.casefold()
    offset = next((position for term in focus if (position := folded.find(term.casefold())) >= 0), None)

    if offset is None:
        offsets = [folded.find(term.casefold()) for term in terms]
        offset = min((position for position in offsets if position >= 0), default=0)

    start = max(0, offset - 120)
    return ("…" if start else "") + text[start:start + limit] + ("…" if start + limit < len(text) else "")


def _news_excerpt(siren, body):
    """사고를 번호로 나열한 기사에서는 같은 날짜·시각·지역의 대목을 사용합니다."""

    events = list(NEWS_EVENT.finditer(body))

    if len(events) < 2:
        return _excerpt(body, limit=1800)

    day, clock = siren["accident_date"], siren["accident_time"]

    if not day or not clock:
        return None

    region, _, _, _ = accident_clues(siren)

    for index, event in enumerate(events):
        month, day_number, event_clock = event.groups()

        if (int(month), int(day_number), event_clock.zfill(5)) != (day.month, day.day, clock.strftime("%H:%M")):
            continue

        end = events[index + 1].start() if index + 1 < len(events) else len(body)
        passage = re.split(r"\s+-\s+\(|\s+▲", body[event.start() + 1:end], maxsplit=1)[0]

        if region and _contains(passage, region):
            return _excerpt(passage, limit=1800)

    return None


def _company_only(codes, matches, rules):
    """담당자 리포트에 배정하지 않고 전사 브리핑에만 싣는 근거인지 판단합니다.

    배정 규칙이 모두 전사 전용(company_only)이거나 초기 단계 수사 기사면 전사 전용입니다.
    법령처럼 다른 규칙(예: 산업안전 법령 제·개정 M2)도 함께 걸리면 그 규칙으로는 배정합니다(_domain_routes).
    """

    return ((bool(codes) and all(rules[code].get("company_only") for code in codes))
            or any(match["basis"] == "early_stage" for match in matches))


def _domain_routes(codes, matches, rules):
    """전사 전용 규칙(중대재해 대응 등)을 뺀 배정 규칙과 근거입니다. 남은 규칙으로만 분야를 배정합니다."""

    def kept(code):
        return not rules[code].get("company_only")

    return [code for code in codes if kept(code)], [match for match in matches if kept(match["code"])]


def _assign(reports, evidence_id, rules, codes, matches, *, reminder_days=None):
    for domain, report in reports.items():
        primary = next((code for code in codes if rules[code]["primary"] == domain), None)
        reference = next((code for code in codes if domain in rules[code]["references"]), None)
        # '관련 업무 담당자'나 사이렌 다시 읽기 신호로 찾은 분야는 검토 후보가 아니라 참조로 둡니다.
        reference = reference or next((
            match["code"] for match in matches
            if match.get("basis") in REFERENCE_BASES and rules[match["code"]]["primary"] == domain
        ), None)
        relevant = [
            match["code"] for match in matches
            if match.get("basis") not in REFERENCE_BASES
            and (domain == rules[match["code"]]["primary"] or domain in rules[match["code"]]["references"])
        ]

        if reminder_days is not None:
            if relevant:
                report["deadline_reminders"].append({
                    "evidence_id": evidence_id, "days_remaining": reminder_days,
                    "routing_status": "suggested" if primary or reference else "review",
                })

            continue

        if primary:
            report["primary"].append({"evidence_id": evidence_id, "code": primary, "default_action": rules[primary]["action"]})
            continue

        if reference:
            report["references"].append({"evidence_id": evidence_id, "code": reference})
            continue

        if relevant:
            report["review"].append({"evidence_id": evidence_id, "possible_codes": relevant})


def _selection(source, start, end, as_of, deadline_offsets):
    published = source["published_date"]
    in_period = published is not None and start <= published <= end
    deadline = source.get("opinion_end_date")
    days_remaining = (deadline - as_of).days if source.get("deadline_not_elapsed") else None
    labels = ["published_in_period"] if in_period else []

    if deadline_offsets is None:
        if days_remaining is not None:
            labels.append("deadline_not_elapsed")
    elif days_remaining in deadline_offsets:
        labels.append("deadline_reminder")

        if not in_period:
            return labels, days_remaining

    return labels, None


def collect_evidence(connection, config, domains, start, end, as_of, *, daily=False):
    rules = config["rules"]
    law_policy = config["law_reference_policy"]
    deadline_offsets = config["daily_deadline_days"] if daily else None

    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        cur.execute("SET LOCAL TIME ZONE 'Asia/Seoul'")
        cur.execute("SET LOCAL statement_timeout = '15s'")
        official, sirens = _read_sources(cur, start, end, as_of, deadline_offsets)
        chunks, news = _read_support(cur, official, sirens, include_news_body="M6" in domains)

        # 사이렌과 같은 사고로 판정된 독립 기사는 따로 싣지 않는 대신 그 사이렌의 관련 보도로 붙입니다.
        for content_id, articles in _matched_standalone_news(cur, sirens).items():
            linked = {article["source_url"] for article in news[content_id]}
            news[content_id].extend(article for article in articles if article["source_url"] not in linked)
        sources = official + sirens
        references = [
            law_mentions(source, [chunk for chunk in chunks[source["document_id"]]
                                 if chunk["content_id"] is None or chunk["content_id"] == source["content_id"]],
                         law_policy)
            for source in sources
        ]
        saved_links = read_siren_law_links(cur, {source["content_id"] for source in sirens if source["content_id"] is not None})

        for source, mentions in zip(sources, references, strict=True):
            if source["feed"] != SIREN_FEED:
                continue

            for key, basis in saved_links.get(source["content_id"], {}).items():
                if basis == "source_citation" or key not in mentions:
                    mentions[key] = basis

        articles = read_articles(cur, {key for mentions in references for key in mentions}, as_of)
        similar = read_similar_accidents(cur, sirens, start) if {"M5", "M6"}.intersection(domains) else {}

    reports = {
        domain: {**config["domains"][domain], "primary": [], "references": [], "review": []}
        for domain in domains
    }

    if daily:
        for report in reports.values():
            report["deadline_reminders"] = []

    evidence = {}

    for source, mentions in zip(sources, references, strict=True):
        evidence_id = f"siren:{source['siren_id']}" if "siren_id" in source else f"document:{source['document_id']}"
        related_news = news[source["content_id"]]
        codes, matches = _match_routes(source, rules)

        signals = []

        if "siren_id" in source:
            signals = _siren_signals(source, related_news, rules, codes)
        elif source["feed"] in NEWS_FEEDS:
            # 사이렌에 없는 독립 사고 기사도 같은 신호로 다시 읽습니다. 기사 제목과 저장된 사고 대목(본문 근거)을 봅니다.
            article = {"accident_type": source.get("accident_type"),
                       "description": f"{source.get('title') or ''} {source.get('body_text') or ''}"}
            signals = _siren_signals(article, [], rules, codes, own_label="사고 기사", type_label="기사 재해유형")
        matches += signals

        for article in related_news:
            article.pop("lead", None)  # 배정 신호 판단에만 쓰고 근거 JSON에는 남기지 않습니다(대표 기사 대목은 body_excerpt).

        keywords = sorted({term for match in matches if match["basis"] != "siren_signal" for term in match["keywords"]})
        attachments = _support_for(source, chunks[source["document_id"]], keywords)
        body = source.pop("body_text", None)
        findings = _finding_terms(source)
        selection, reminder_days = _selection(source, start, end, as_of, deadline_offsets)
        # 저장된 연결과 새로 찾은 조문을 합친 뒤 직접 인용을 우선합니다.
        ordered = sorted(mentions.items(), key=lambda pair: pair[1] != "source_citation")
        related_laws = [{**articles[key], "basis": basis} for key, basis in ordered if key in articles]
        evidence[evidence_id] = {
            **source, "selection": selection, "rule_matches": matches, "suggested_routes": codes,
            # 독립 기사의 근거 대목은 저장 단계에서 650자 이내로 검증되므로 끝(피해·경위)이 잘리지 않게 그대로 둡니다.
            "body_excerpt": _excerpt(body, keywords, focus=findings,
                                     limit=1200 if findings else 1100 if source["feed"] == VERDICT_FEED
                                     else 650 if source["feed"] in NEWS_FEEDS else 560) if body else None,
            "chunks": attachments, "related_news": related_news,
            # 다른 분야를 참조로 붙인 근거 문장. 그 분야 리포트를 쓸 때 원문 자료로 함께 넘깁니다.
            "routing_signals": [{"domain": rules[match["code"]]["primary"], "signal": match["signal"],
                                 "source": match["source"], "quote": match["quote"]} for match in signals],
            "related_laws": related_laws[:law_policy["max_items"]],
            "similar_accidents": similar.get(source.get("siren_id"), []),
        }
        # 사고(사이렌·사고 기사·재해조사), 중대재해 대응(중대재해처벌법·비상대응)과 초기 단계 수사 기사는
        # 모든 담당자의 공통 업무라 담당자 리포트에 배정하지 않고, 근거에 남겨 전사 브리핑의 미배정 소식으로 싣습니다.
        if not _company_only(codes, matches, rules):
            domain_codes, domain_matches = _domain_routes(codes, matches, rules)
            _assign(reports, evidence_id, rules, domain_codes, domain_matches, reminder_days=reminder_days)

    return {
        "routing_version": config["version"],
        "mode": "daily" if daily else "period",
        "report_fields": config["report_fields"],
        "priority_policy": config["priority_policy"],
        "writing_policy": config["writing_policy"],
        "period": {"start": start, "end": end, "as_of": as_of, "timezone": "Asia/Seoul"},
        "reports": reports,
        "unclassified": [key for key, item in evidence.items() if not item["rule_matches"]],
        "evidence": evidence,
    }
