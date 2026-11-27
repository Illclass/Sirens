"""리포트의 소식에 원문에서 인용한 조문과 관련 조문을 연결합니다."""
import re
from urllib.parse import quote


LAW_FEED = "LAW_GO_KR_STATUTES"
ARTICLE_NUMBER = re.compile(r"제(\d+)조(?:의(\d+))?")


def _compact(text):
    return re.sub(r"[\s·ㆍ]", "", text)


def _normalized_article(number):
    match = ARTICLE_NUMBER.fullmatch(number)

    if not match:
        return None

    article, branch = match.groups()
    return f"제{int(article)}조" + (f"의{int(branch)}" if branch else "")


def law_mentions(source, chunks, policy):
    """원문이 직접 인용한 조문을 우선하고 작업별 관련 조문을 덧붙입니다."""

    values = [
        source.get(key) for key in ("title", "description", "body_text", "purpose", "major_changes")
    ]
    values.extend(source.get("prevention_measures") or [])
    values.extend(chunk["chunk_text"] for chunk in chunks)
    texts = [_compact(value) for value in values if isinstance(value, str) and value]
    explicit = {}

    for law_name, aliases in policy["names"].items():
        names = "|".join(re.escape(_compact(name)) for name in (law_name, *aliases))
        pattern = re.compile(rf"(?:{names})[」』”\"'〉》)]*(제\d+조(?:의\d+)?)")

        for text in texts:
            for match in pattern.finditer(text):
                explicit[(law_name, _normalized_article(match[1]))] = "source_citation"

    # 서로 다른 대목을 엮지 않도록 한 원문이나 청크 안에서 작업 단서를 확인합니다.
    for rule in policy["topics"]:
        terms = [_compact(term) for term in rule["all_terms"]]

        if any(all(term in text for term in terms) for text in texts):
            key = rule["law"], rule["article"]
            explicit.setdefault(key, "related_work")

    return explicit


def _article_url(law_name, article_number):
    path = "/".join(quote(part, safe="") for part in ("법령", _compact(law_name), article_number))
    return "https://www.law.go.kr/" + path


def read_articles(cur, keys, as_of):
    """리포트 발행일에 시행 중인 조문과 연결된 청크를 조회합니다."""

    if not keys:
        return {}

    names, numbers = zip(*sorted(keys))
    cur.execute(
        """
        WITH requested AS (
            SELECT * FROM unnest(%(names)s::text[], %(numbers)s::text[]) AS r(law_name, article_number)
        ), eligible_versions AS (
            SELECT DISTINCT ON (v.law_id) l.law_name, v.law_key, v.effective_date
            FROM public.law_versions v JOIN public.laws l USING (law_id)
            WHERE l.law_name = ANY(%(names)s)
              AND v.effective_date <= %(as_of)s AND v.full_text_status = 'processed'
            ORDER BY v.law_id, v.effective_date DESC, v.promulgation_date DESC NULLS LAST, v.law_key DESC
        )
        SELECT v.law_name, v.law_key, v.effective_date AS version_effective_date, d.source_url AS version_url,
               a.id AS law_article_id, a.article_number, a.article_title,
               COALESCE(a.article_effective_date, v.effective_date) AS effective_date,
               proof.chunk_id, proof.chunk_text
        FROM requested r
        JOIN eligible_versions v USING (law_name)
        JOIN public.law_articles a ON a.law_key = v.law_key AND a.article_number = r.article_number
        JOIN public.source_feed f ON f.code = %(feed)s
        JOIN public.source_document d ON d.feed_id = f.feed_id AND d.external_id = v.law_key
        JOIN LATERAL (
            SELECT c.chunk_id, c.chunk_text
            FROM public.content_law_article la
            JOIN public.document_chunks c ON c.content_id = la.content_id AND c.document_id = d.document_id
            WHERE la.law_article_id = a.id AND c.is_current
            ORDER BY c.chunk_index, c.chunk_id
            LIMIT 1
        ) proof ON true
        WHERE COALESCE(a.article_effective_date, v.effective_date) <= %(as_of)s
          AND d.processing_status = 'processed'
        """,
        {"names": list(names), "numbers": list(numbers), "as_of": as_of, "feed": LAW_FEED},
    )
    result = {}

    for row in cur.fetchall():
        row["source_url"] = _article_url(row["law_name"], row["article_number"])
        row["excerpt"] = " ".join(row.pop("chunk_text").split())[:760]
        result[row["law_name"], row["article_number"]] = row

    return result
