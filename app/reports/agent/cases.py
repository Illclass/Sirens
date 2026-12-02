"""에이전트 브리핑 사고 보고서의 대상 고르기와 사이렌↔공식 통계 유형 연결입니다(모델 없음).

- 대상: 보고 대상일(발행일 전날)에 새로 게시된 사이렌 사고입니다. 게시일은 일일 리포트와 같은 기준
  (사이렌 콘텐츠 게시일, 없으면 카드 게시일)으로 셉니다.
- 순서: 사고 유형별로 묶고, 사고가 많은 유형 → 사망자가 많은 유형 순입니다. 유형 안에서는 사망자 → 부상자 →
  최근 사고일 순입니다. 첫 유형의 첫 사고가 대표 보고서이고, '다른 사고 보기'는 같은 유형 안에서,
  '다른 유형 보기'는 다음 유형으로 넘어갑니다.
- 유형 연결: 사이렌 재해유형 이름은 공식 통계와 다릅니다('맞음' ↔ '물체에 맞음'). 공식 통계와 나란히 보여줄 때만
  OFFICIAL_TYPES로 바꾸고, 뜻이 겹치지 않는 유형(온열질환·중독·질식 묶음)은 연결하지 않습니다.
"""
from app.reports.home.issues import casualties

# 사이렌 재해유형 → 고용노동부 사고사망 통계 재해유형. None은 공식 통계에 대응 항목이 분명하지 않은 유형입니다.
OFFICIAL_TYPES = {
    "떨어짐": "떨어짐",
    "끼임": "끼임",
    "부딪힘": "부딪힘",
    "맞음": "물체에 맞음",
    "깔림·뒤집힘": "깔림·뒤집힘",
    "무너짐": "무너짐",
    "감전": "감전",
    "빠짐·익사": "빠짐·익사",
    "익사": "빠짐·익사",
    "절단·베임·찔림": "절단·베임·찔림",
    "이상온도 접촉": "이상온도 접촉",
    "화재": "화재·폭발·파열",
    "폭발·파열": "화재·폭발·파열",
    "화재·폭발": "화재·폭발·파열",
    # 공식 통계 분류 안내(질식은 산소결핍, 중독은 화학물질 누출·접촉)를 따릅니다.
    "질식": "산소결핍",
    "중독": "화학물질 누출·접촉",
    # 온열질환은 질병이라 사고 유형(이상온도 접촉)과 같지 않고, 중독·질식은 두 통계 항목에 걸쳐 연결하지 않습니다.
    "온열질환": None,
    "중독·질식": None,
}


def official_type(accident_type):
    """사이렌 재해유형의 공식 통계 유형입니다. 모르는 유형이나 대응 항목이 없으면 None입니다."""

    return OFFICIAL_TYPES.get(accident_type or "")


def load_new_sirens(connection, target_date):
    """보고 대상일에 게시된 사이렌 사고를 읽습니다(DB는 읽기만 함)."""

    rows = connection.execute(
        """
        SELECT s.id, s.title, t.name, s.accident_date, s.accident_time, s.region, s.industry, s.cause_object,
               s.description, board.news_date
        FROM public.sirens s
        LEFT JOIN public.content c ON c.content_id = s.content_id
        LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
        CROSS JOIN LATERAL (
            SELECT COALESCE((c.content_date AT TIME ZONE 'Asia/Seoul')::date, s.published_date) AS news_date
        ) board
        WHERE board.news_date = %s
        ORDER BY s.id
        """,
        (target_date,),
    ).fetchall()
    keys = ("siren_id", "title", "accident_type", "accident_date", "accident_time", "region", "industry",
            "cause_object", "description", "published_date")
    return [dict(zip(keys, row)) for row in rows]


def order_cases(sirens):
    """사이렌 사고를 유형별 묶음으로 정렬합니다.

    입력: load_new_sirens 결과
    출력: [{"accident_type", "official_type", "cases": [{..., "siren_id"(문자열), "deaths", "injuries", "official_type"}]}]
          첫 묶음의 첫 사고가 대표 보고서입니다. 사고가 없으면 빈 목록입니다.
    """

    groups = {}

    for siren in sirens:
        deaths, injuries = casualties(siren.get("description"))
        kind = siren.get("accident_type") or "기타"
        case = {**siren, "siren_id": str(siren["siren_id"]), "deaths": deaths, "injuries": injuries,
                "official_type": official_type(kind)}
        groups.setdefault(kind, []).append(case)

    def case_order(case):
        day = case.get("accident_date")
        return -case["deaths"], -case["injuries"], -(day.toordinal() if day else 0), case["siren_id"]

    ordered = [{"accident_type": kind, "official_type": official_type(kind), "cases": sorted(cases, key=case_order)}
               for kind, cases in groups.items()]
    return sorted(ordered, key=lambda group: (-len(group["cases"]),
                                              -max(case["deaths"] for case in group["cases"]), group["accident_type"]))
