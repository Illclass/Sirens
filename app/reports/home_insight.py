"""홈 'AI 전체 요약'의 '오늘의 인사이트' 한 줄입니다(모델 없음).

오늘 들어온 소식이 평소나 다른 소식과 비교해 무엇을 말하는지를, 코드가 계산한 사실로 한 문장만 씁니다.
후보마다 문턱을 넘을 때만 문장을 만들고, 아래 우선순위에서 첫 후보 하나만 고릅니다. 넘는 후보가 없으면 쓰지 않습니다.

1. weekly_rise  이번 주(보고 대상일까지 7일) 공개 사이렌 유형 수가 직전 4주 주 평균의 1.5배 이상이고 3건 이상
                (사이렌은 며칠치를 몰아 올리는 날이 있어 하루가 아니라 주 단위로 비교합니다)
2. cluster      오늘 사이렌 중 같은 유형이 3건 이상이거나 같은 작업(비계·지붕 등)이 2건 이상
3. link         오늘 고용노동부 보도자료 제목이 오늘 들어온 사고(사이렌·사고 기사)의 유형과 같은 주제
4. penalty      오늘 1심 이상 판결이 있을 때, 최근 90일 1심 이상 판결 중 실형 비율
5. season       이번 달 계절 위험(대설·한파·호우·폭염 등)과 관련된 오늘 소식

DB가 필요한 후보(1, 4)는 연결이 없으면 건너뜁니다.
"""
import re
from collections import Counter
from datetime import timedelta

from app.news.verdicts import COURT_STAGES
from app.reports.agent_cases import official_type
from app.reports.agent_overview import TYPE_WORDS
from app.reports.agent_patterns import work_keyword
from app.reports.agent_weather import HAZARDS
from app.reports.home_issues import penalty

SIREN_FEED = "KOSHA_SIRENS"
ACCIDENT_NEWS_FEEDS = ("NAVER_NEWS", "WEB_NEWS")
PRESS_FEED = "MOEL_PRESS"
VERDICT_FEED = "NEWS_VERDICT"
WEEK_DAYS = 7
BASE_WEEKS = 4
RISE_RATIO = 1.5
MIN_WEEK = 3
MIN_SAME_TYPE = 3
MIN_SAME_WORK = 2
PENALTY_DAYS = 90
MIN_PENALTY_BASE = 5
ORDER = ("weekly_rise", "cluster", "link", "penalty", "season")
# 보도자료 제목의 사고 유형 단어('충돌', '전도' 등)는 사고 말고도 쓰여, 사고 문맥 단어가 함께 있을 때만 연결합니다.
PRESS_CONTEXT = re.compile(r"사고|재해|사망|예방|안전|위험|중대재해")


def _today(evidence, target, feeds):
    day = target.isoformat()
    return [record for record in evidence.values()
            if record.get("feed") in feeds and str(record.get("published_date")) == day]


def _copula(word):
    """'~이었다/~였다'를 받침에 맞게 붙입니다."""

    last = word[-1] if word else ""
    final = "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 != 0
    return word + ("이었다" if final else "였다")


def weekly_rise(connection, target):
    """이번 주 공개 사이렌 유형 수가 직전 4주 주 평균보다 크게 늘었는지 봅니다(게시일 기준)."""

    week_start = target - timedelta(days=WEEK_DAYS - 1)
    base_start = week_start - timedelta(days=WEEK_DAYS * BASE_WEEKS)
    rows = connection.execute(
        """
        SELECT t.name,
               count(*) FILTER (WHERE board.day >= %s) AS this_week,
               count(*) FILTER (WHERE board.day < %s) AS before
        FROM public.sirens s
        LEFT JOIN public.content c ON c.content_id = s.content_id
        JOIN public.accident_types t ON t.id = s.accident_type_id
        CROSS JOIN LATERAL (
            SELECT COALESCE((c.content_date AT TIME ZONE 'Asia/Seoul')::date, s.published_date) AS day
        ) board
        WHERE board.day BETWEEN %s AND %s
        GROUP BY t.name
        """,
        (week_start, week_start, base_start, target),
    ).fetchall()
    found = []

    for name, this_week, before in rows:
        average = before / BASE_WEEKS

        if this_week >= MIN_WEEK and this_week >= average * RISE_RATIO:
            found.append((this_week - average, name, this_week, before))

    if not found:
        return None

    _, name, this_week, before = max(found)
    # 4주 합계와 1주 건수를 바로 이으면 줄어든 것처럼 읽혀 주 평균을 함께 씁니다.
    average = f"{before / BASE_WEEKS:.1f}".rstrip("0").rstrip(".")
    text = (f"{name} 공개 사이렌이 이번 주 {this_week}건으로, 직전 4주 주 평균 {average}건(총 {before}건)보다 늘었다."
            if before else f"직전 4주 없던 {name} 공개 사이렌이 이번 주에만 {this_week}건 들어왔다.")
    return {"kind": "weekly_rise", "text": text,
            "facts": {"accident_type": name, "this_week": this_week, "previous_4_weeks": before}}


def cluster(sirens):
    """오늘 사이렌이 한 유형이나 한 작업에 몰렸는지 봅니다."""

    if len(sirens) < 2:
        return None

    types = Counter(record.get("accident_type") for record in sirens if record.get("accident_type"))
    kind, count = types.most_common(1)[0] if types else (None, 0)
    same = [record for record in sirens if record.get("accident_type") == kind]
    works = Counter(filter(None, (work_keyword(record.get("description"), record.get("title")) for record in same)))
    work, work_count = works.most_common(1)[0] if works else (None, 0)

    if count >= MIN_SAME_TYPE:
        text = (f"오늘 사이렌 {len(sirens)}건 중 {count}건이 {kind}이고, 그중 {work_count}건이 {work} 작업이었다."
                if work_count >= MIN_SAME_WORK else f"오늘 사이렌 {len(sirens)}건 중 {count}건이 {_copula(kind)}.")
        return {"kind": "cluster", "text": text,
                "facts": {"sirens": len(sirens), "accident_type": kind, "count": count,
                          "work": work if work_count >= MIN_SAME_WORK else None, "work_count": work_count}}

    all_works = Counter(filter(None, (work_keyword(record.get("description"), record.get("title")) for record in sirens)))
    work, work_count = all_works.most_common(1)[0] if all_works else (None, 0)

    if work_count >= MIN_SAME_WORK:
        return {"kind": "cluster", "text": f"오늘 사이렌 {len(sirens)}건 중 {work_count}건이 {work} 작업 중 사고였다.",
                "facts": {"sirens": len(sirens), "work": work, "work_count": work_count}}

    return None


def link(evidence, target):
    """오늘 보도자료 제목이 오늘 들어온 사고 유형과 같은 주제인지 봅니다."""

    accidents = _today(evidence, target, (SIREN_FEED, *ACCIDENT_NEWS_FEEDS))
    kinds = Counter(filter(None, (official_type(record.get("accident_type")) for record in accidents)))

    for press in _today(evidence, target, (PRESS_FEED,)):
        title = press.get("title") or ""

        if not PRESS_CONTEXT.search(title):
            continue

        for kind, count in kinds.most_common():
            pattern = TYPE_WORDS.get(kind)

            if pattern and re.search(pattern, title):
                return {"kind": "link",
                        "text": f"고용노동부가 '{title}' 보도자료를 낸 날, {kind} 사고 소식도 {count}건 들어왔다.",
                        "facts": {"press": title, "accident_type": kind, "count": count}}

    return None


def penalty_trend(connection, evidence, target):
    """오늘 1심 이상 판결이 있으면 최근 90일 1심 이상 판결 중 실형 비율을 봅니다."""

    today = [record for record in _today(evidence, target, (VERDICT_FEED,))
             if (record.get("verdict_news") or {}).get("stage") in COURT_STAGES]

    if not today:
        return None

    rows = connection.execute(
        """
        SELECT metadata->'verdict_news' FROM public.source_document
        WHERE document_kind = 'NEWS_ARTICLE' AND metadata ? 'verdict_news'
          AND published_date BETWEEN %s AND %s
        """,
        (target - timedelta(days=PENALTY_DAYS - 1), target),
    ).fetchall()
    verdicts = [verdict for (verdict,) in rows if verdict and verdict.get("stage") in COURT_STAGES]

    if len(verdicts) < MIN_PENALTY_BASE:
        return None

    def prison(verdict):
        return any((value := penalty(item.get("outcome"))) and value["rank"] == 3
                   for item in verdict.get("defendants") or [])

    real = sum(prison(verdict) for verdict in verdicts)
    return {"kind": "penalty",
            "text": f"오늘 1심 이상 판결이 {len(today)}건 나왔다. 최근 90일 1심 이상 판결 {len(verdicts)}건 중 실형은 {real}건이다.",
            "facts": {"today": len(today), "verdicts_90_days": len(verdicts), "prison": real}}


def season(evidence, target, as_of):
    """이번 달 계절 위험과 관련된 오늘 소식이 있는지 봅니다."""

    records = _today(evidence, target, (SIREN_FEED, *ACCIDENT_NEWS_FEEDS, PRESS_FEED))

    for hazard in HAZARDS:
        if as_of.month not in hazard["months"]:
            continue

        pattern = f"{hazard['siren']}|{hazard['news']}"
        matched = [record for record in records
                   if re.search(pattern, " ".join(filter(None, (record.get("title"), record.get("description"),
                                                               record.get("body_excerpt")))))]

        if matched:
            first = matched[0]
            sample = (first.get("title") or "" if first.get("feed") != SIREN_FEED
                      else f"{first.get('region') or ''} {first.get('accident_type') or ''} 사이렌")
            return {"kind": "season",
                    "text": f"{hazard['name']} 시기에 관련 소식이 {len(matched)}건 들어왔다({sample.strip()}).",
                    "facts": {"hazard": hazard["code"], "count": len(matched)}}

    return None


def home_insight(evidence, target, as_of, connection=None):
    """오늘의 인사이트 한 줄입니다. 출력: {"kind", "text", "facts"} 또는 None. DB 후보는 connection이 있을 때만 봅니다."""

    sirens = _today(evidence, target, (SIREN_FEED,))
    builders = {
        "weekly_rise": lambda: weekly_rise(connection, target) if connection is not None else None,
        "cluster": lambda: cluster(sirens),
        "link": lambda: link(evidence, target),
        "penalty": lambda: penalty_trend(connection, evidence, target) if connection is not None else None,
        "season": lambda: season(evidence, target, as_of),
    }

    for kind in ORDER:
        found = builders[kind]()

        if found:
            return found

    return None

