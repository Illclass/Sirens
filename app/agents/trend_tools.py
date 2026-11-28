"""DB 원천 데이터로 계산하는 추세·이력 도구입니다(읽기 전용).

숫자는 모두 SQL로 계산하고, 증가·감소 판정도 코드가 정합니다. 모델은 이 결과를 근거로 인용해 문장만 씁니다.

- 사고 추세: 사이렌 사고를 게시일 기준으로 셉니다. 사고 후 며칠 뒤 게시되므로 사고일로 세면 최근 구간이 늘 적게 잡혀
  '감소'로 보이기 때문입니다. 최근 30일·90일을 직전 같은 길이 기간, 전년 같은 기간과 비교합니다.
- 법령 개정 이력: 같은 법령 이름이 제목에 들어간 최근 1년의 제·개정·예고·고시 문서입니다.
"""
import hashlib
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from app.agents.evidence import Evidence
from app.agents.tools import Tool


WINDOWS = (30, 90)
MIN_COUNT = 3          # 최근 건수가 이보다 적으면 증감을 판단하지 않습니다(1건→2건을 '2배 증가'로 과장하지 않음).
RISE_RATIO = 1.5       # 비교 기간보다 이 배수 이상이면 증가, 역수 이하면 감소로 봅니다.
LAW_FEEDS = ("MOEL_REVISION", "MOEL_LAWMAKING", "MOEL_INSTRUCTION")
ACCIDENT_TYPES = ("떨어짐", "끼임", "깔림·뒤집힘", "맞음", "부딪힘", "무너짐", "감전", "화재·폭발", "폭발·파열", "질식", "중독",
                  "중독·질식", "빠짐·익사", "이상온도 접촉", "절단·베임·찔림")


def judge(current, previous, last_year):
    """최근 건수와 비교 기간 건수로 증감을 정합니다. 비교는 직전 기간과 전년 같은 기간 중 큰 쪽을 기준으로 합니다."""

    if current < MIN_COUNT:
        return "표본 적음"

    base = max(previous, last_year)

    if base == 0 or current >= base * RISE_RATIO:
        return "증가"

    if current * RISE_RATIO <= min(previous, last_year) and min(previous, last_year) >= MIN_COUNT:
        return "감소"

    return "비슷"


def count_sirens(connection, as_of, *, accident_type=None, keyword=None, industry=None):
    """조건에 맞는 사이렌 사고 수를 기간별로 셉니다.

    출력: {기간 일수: {"current", "previous", "last_year", "label", "range"}}
    """

    as_of = as_of if isinstance(as_of, date) else date.fromisoformat(str(as_of)[:10])
    counts = {}

    for days in WINDOWS:
        start = as_of - timedelta(days=days - 1)
        year = timedelta(days=365)
        ranges = {"current": (start, as_of), "previous": (start - timedelta(days=days), start - timedelta(days=1)),
                  "last_year": (start - year, as_of - year)}
        values = {}

        for name, (low, high) in ranges.items():
            values[name] = connection.execute(
                """
                SELECT count(*) FROM public.sirens s LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
                LEFT JOIN public.content c ON c.content_id = s.content_id
                WHERE COALESCE((c.content_date AT TIME ZONE 'Asia/Seoul')::date, s.published_date) BETWEEN %s AND %s
                  AND (%s::text IS NULL OR t.name = %s)
                  AND (%s::text IS NULL OR strpos(concat_ws(' ', s.description, s.cause_object), %s) > 0)
                  AND (%s::text IS NULL OR s.industry = %s)
                """,
                (low, high, accident_type, accident_type, keyword, keyword, industry, industry),
            ).fetchone()[0]

        counts[days] = {**values, "label": judge(values["current"], values["previous"], values["last_year"]),
                        "range": f"{ranges['current'][0]}~{ranges['current'][1]}"}

    return counts


class TrendArguments(BaseModel):
    accident_type: Literal[ACCIDENT_TYPES] | None = Field(default=None, description="사이렌 재해유형. 모르면 null")
    keyword: str | None = Field(default=None, min_length=2, max_length=20,
                                description="사고 설명·기인물에 들어갈 작업·설비 단어 하나(예: 지게차, 지붕, 탱크)")
    industry: Literal["건설업", "제조업", "기타업"] | None = None


def accident_trend_tool():
    def run(arguments, context):
        if not (arguments.accident_type or arguments.keyword or arguments.industry):
            raise ValueError("재해유형, 작업·설비 단어, 업종 중 하나 이상을 지정하세요.")

        as_of = context.cutoff_date()

        if as_of is None:
            return []

        counts = count_sirens(context.connection, as_of, accident_type=arguments.accident_type,
                              keyword=arguments.keyword, industry=arguments.industry)
        condition = " · ".join(part for part in (arguments.industry, arguments.accident_type,
                                                 f"'{arguments.keyword}' 포함" if arguments.keyword else None) if part)
        lines = [f"최근 {days}일({value['range']}) {value['current']}건, 직전 {days}일 {value['previous']}건, "
                 f"전년 같은 기간 {value['last_year']}건 → {value['label']}" for days, value in counts.items()]
        key = hashlib.sha256(condition.encode()).hexdigest()[:10]
        return [Evidence(evidence_id=f"trend:{key}", kind="trend",
                         title=f"사이렌 중대재해 게시 추세 · {condition}", text="\n".join(lines),
                         metadata={"condition": condition, "labels": {str(days): value["label"] for days, value in counts.items()},
                                   "basis": "사이렌 게시일 기준, 판정은 코드 계산(최근 3건 미만은 표본 적음)"})]

    return Tool("accident_trend",
                "사이렌 중대재해의 최근 30일·90일 건수를 직전 같은 기간, 전년 같은 기간과 비교한다. 재해유형·작업/설비 단어·업종으로 "
                "좁힌다. '최근 이런 사고가 늘었는지' 판단할 때 쓴다. 증감 판정은 코드가 계산한 값이다.",
                TrendArguments, run)


class LawHistoryArguments(BaseModel):
    law_name: str = Field(min_length=3, max_length=60, description="법령·고시 이름(예: 산업안전보건법 시행령)")


def law_history_tool():
    def run(arguments, context):
        subject = context.extra["subject"]
        as_of = context.cutoff_date()

        if as_of is None:
            return []

        rows = context.connection.execute(
            """
            SELECT d.document_id, d.title, d.published_date, d.source_url, f.code
            FROM public.source_document d JOIN public.source_feed f USING (feed_id)
            WHERE f.code = ANY(%s) AND strpos(d.title, %s) > 0
              AND d.published_date BETWEEN %s AND %s AND d.document_id <> %s
            ORDER BY d.published_date DESC, d.document_id
            LIMIT 8
            """,
            (list(LAW_FEEDS), arguments.law_name, as_of - timedelta(days=365), as_of, subject.get("document_id") or 0),
        ).fetchall()
        kinds = {"MOEL_REVISION": "제·개정 공포", "MOEL_LAWMAKING": "입법·행정예고", "MOEL_INSTRUCTION": "훈령·예규·고시"}
        lines = [f"{published} {kinds[code]} · {title}" for _, title, published, _, code in rows]
        text = "\n".join(lines) if lines else "최근 1년 안에 같은 이름의 다른 개정·예고 문서가 없습니다."
        key = hashlib.sha256(arguments.law_name.encode()).hexdigest()[:10]
        return [Evidence(evidence_id=f"lawhistory:{key}", kind="law_history",
                         title=f"최근 1년 개정·예고 이력 · {arguments.law_name}", text=text,
                         metadata={"law_name": arguments.law_name, "count": len(rows)})]

    return Tool("law_history",
                "같은 법령·고시의 최근 1년 제·개정 공포, 입법·행정예고, 훈령·고시 문서를 날짜순으로 본다. 이번 개정이 앞선 개정의 "
                "후속인지, 짧은 기간에 여러 번 바뀌는지 판단할 때 쓴다.", LawHistoryArguments, run)
