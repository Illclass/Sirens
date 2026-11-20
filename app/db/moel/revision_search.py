"""제·개정 법령 청크의 별표·키워드·벡터 검색"""
import re
from functools import lru_cache

from kiwipiepy import Kiwi
from pgvector import Vector
from psycopg import sql
from psycopg.rows import dict_row

from app.db.moel.press import EMBEDDING_DIMENSIONS


APPENDIX = re.compile(r"별표\s*([0-9]+)(?:\s*의\s*([0-9]+))?(?![0-9]|\s*의\s*[0-9])")
GENERAL_TERMS = {"개정", "전후", "현행", "정원", "정원표", "비교", "변경", "증감"}
MODEL = "text-embedding-3-small"


@lru_cache(maxsize=1)
def tokenizer():
    return Kiwi(num_workers=1)


def appendix_pattern(query):
    numbers = [number + (f"[[:blank:]]*의[[:blank:]]*{sub}" if sub else "")
               for number, sub in APPENDIX.findall(query)]

    if not numbers:
        return None

    alternatives = "|".join(dict.fromkeys(numbers))
    return rf"(^|\n)[[:blank:]]*\[별표[[:blank:]]*({alternatives})[[:blank:]]*\][[:blank:]]*(\n|$)"


def table_keywords(query):
    """표 위치를 지칭하는 구절을 제외하고 질문에서 행 이름 추출"""

    text = APPENDIX.sub("", query)
    location = re.search(r"에서\s+", text)

    if location and re.search(r"표|별첨", text[:location.start()]):
        text = text[location.end():]

    text = re.sub(r"(?:전체|총)\s*정원", " 총계 ", text)
    terms = []
    previous_end = -1

    for token in tokenizer().tokenize(text):
        if token.tag not in {"NNG", "NNP", "SL"}:
            previous_end = -1
            continue

        if token.start == previous_end:
            terms[-1] += token.form
        else:
            terms.append(token.form)

        previous_end = token.start + token.len

    names = [word for word in terms if len(word) > 1]
    specific = [word for word in names if word not in GENERAL_TERMS]

    return list(dict.fromkeys(specific or names))[:12]


def rank_query(connection, candidates, parameters, vector, pattern, keywords, top_k):
    """DB에서 후보를 정렬하고 상위 청크만 반환"""

    statement = sql.SQL(
        """
        WITH candidates AS ({}),
        ranked AS (
            SELECT chunk_id, document_id, chunk_index, chunk_text, title, source_url,
                   attachment_url, source_file_key, page_start, page_end,
                   1 - (embedding <=> %s) AS similarity,
                   COALESCE(split_part(chunk_text, chr(10) || chr(10), 1) ~ %s, FALSE) AS appendix_match,
                   (SELECT count(*) FROM unnest(%s::text[]) AS keywords(word)
                    WHERE strpos(lower(CASE WHEN strpos(chunk_text, chr(10) || chr(10)) > 0
                        THEN substring(chunk_text FROM strpos(chunk_text, chr(10) || chr(10)) + 2)
                        ELSE chunk_text END), word) > 0) AS keyword_hits
            FROM candidates
        )
        SELECT * FROM ranked
        ORDER BY appendix_match DESC, keyword_hits DESC, similarity DESC NULLS LAST, chunk_id
        LIMIT %s
        """
    ).format(candidates)

    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(statement, (*parameters, vector, pattern, keywords, top_k))
        return cursor.fetchall()


def search_chunks(connection, query, query_vector, *, top_k=5, post_id=None, keywords=None, hybrid=True):
    """같은 모델의 질문 벡터로 현재 법령 청크와 원본 출처 조회"""

    if not query.strip() or top_k < 1 or len(query_vector) != EMBEDDING_DIMENSIONS:
        raise ValueError("질문, 결과 개수 또는 임베딩 차원이 올바르지 않습니다.")

    pattern = appendix_pattern(query) if hybrid else None
    terms = []

    if hybrid and keywords is not None:
        terms = list(dict.fromkeys(word.strip().lower() for word in keywords if word.strip()))[:12]
    elif pattern:
        terms = [word.lower() for word in table_keywords(query)]

    candidates = sql.SQL(
        """
        SELECT c.chunk_id, c.document_id, c.chunk_index, c.chunk_text, d.title,
               d.source_url, a.source_url AS attachment_url, c.source_file_key,
               c.page_start, c.page_end, c.embedding
        FROM document_chunks c
        JOIN source_document d ON d.document_id = c.document_id
        JOIN source_feed f ON f.feed_id = d.feed_id
        LEFT JOIN document_attachment a ON a.attachment_id = c.attachment_id
        WHERE c.is_current AND c.embedding IS NOT NULL AND f.code = 'MOEL_REVISION'
          AND d.metadata->>'embedding_model' = %s
          AND (%s::text IS NULL OR d.external_id = %s)
        """
    )

    return rank_query(connection, candidates, (MODEL, post_id, post_id),
                      Vector(query_vector), pattern, terms, top_k)
