"""홈 'AI 전체 요약'의 '오늘의 인사이트' 한 줄입니다(모델 없음).

오늘 들어온 소식이 평소나 다른 소식과 비교해 무엇을 말하는지를, 코드가 계산한 사실로 한 문장만 씁니다.
문장은 모두 존댓말(~습니다/~하세요)로 씁니다.
후보마다 문턱을 넘을 때만 문장을 만들고, 아래 우선순위에서 첫 후보 하나만 고릅니다. 넘는 후보가 없으면 쓰지 않습니다.

1. weekly_rise  이번 주(보고 대상일까지 7일) 공개 사이렌 유형 수가 직전 4주 주 평균의 1.5배 이상이고 3건 이상
                (사이렌은 며칠치를 몰아 올리는 날이 있어 하루가 아니라 주 단위로 비교합니다)
2. cluster      오늘 사이렌 중 같은 유형이 3건 이상이거나 같은 작업(비계·지붕 등)이 2건 이상
3. link         오늘 고용노동부 보도자료 제목이 오늘 들어온 사고(사이렌·사고 기사)의 유형과 같은 주제
4. penalty      오늘 1심 이상 판결이 있을 때, 최근 90일 1심 이상 판결 중 실형 비율
5. season       이번 달 계절 위험(대설·한파·호우·폭염 등)과 관련된 오늘 소식

DB가 필요한 후보(1, 4)는 연결이 없으면 건너뜁니다.

인사이트가 없는 날을 위해 에이전트 화면용 한 줄(digest)도 만듭니다(home_digest). 인사이트 → 이번 주 최다 유형과
확인할 것(weekly_focus) → 어제 소식 건수 → 소식 없음 순서로 처음 만들어지는 문장 하나입니다.
"""
import re
from collections import Counter
from datetime import timedelta

from app.news.verdicts import COURT_STAGES
from app.reports.agent.cases import official_type
from app.reports.agent.overview import TYPE_WORDS
from app.reports.agent.patterns import work_keyword
from app.reports.agent.weather import HAZARDS
from app.reports.home.issues import penalty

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
    """'~이었습니다/~였습니다'를 받침에 맞게 붙입니다."""

    last = word[-1] if word else ""
    final = "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 != 0
    return word + ("이었습니다" if final else "였습니다")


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
    text = (f"{name} 공개 사이렌이 이번 주 {this_week}건으로, 직전 4주 주 평균 {average}건(총 {before}건)보다 늘었습니다."
            if before else f"직전 4주 없던 {name} 공개 사이렌이 이번 주에만 {this_week}건 들어왔습니다.")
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
        text = (f"오늘 사이렌 {len(sirens)}건 중 {count}건이 {kind}이고, 그중 {work_count}건이 {work} 작업이었습니다."
                if work_count >= MIN_SAME_WORK else f"오늘 사이렌 {len(sirens)}건 중 {count}건이 {_copula(kind)}.")
        return {"kind": "cluster", "text": text,
                "facts": {"sirens": len(sirens), "accident_type": kind, "count": count,
                          "work": work if work_count >= MIN_SAME_WORK else None, "work_count": work_count}}

    all_works = Counter(filter(None, (work_keyword(record.get("description"), record.get("title")) for record in sirens)))
    work, work_count = all_works.most_common(1)[0] if all_works else (None, 0)

    if work_count >= MIN_SAME_WORK:
        return {"kind": "cluster", "text": f"오늘 사이렌 {len(sirens)}건 중 {work_count}건이 {work} 작업 중 사고였습니다.",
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
                        "text": f"고용노동부가 '{title}' 보도자료를 낸 날, {kind} 사고 소식도 {count}건 들어왔습니다.",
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
            "text": f"오늘 1심 이상 판결이 {len(today)}건 나왔습니다. 최근 90일 1심 이상 판결 {len(verdicts)}건 중 실형은 {real}건입니다.",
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
                    "text": f"{hazard['name']} 시기에 관련 소식이 {len(matched)}건 들어왔습니다({sample.strip()}).",
                    "facts": {"hazard": hazard["code"], "count": len(matched)}}

    return None


# 이번 주 가장 많은 사이렌 유형에 붙이는 확인할 것(코드 고정)입니다. 이름이 여러 갈래인 유형은 같은 문장을 씁니다.
_FIRE = "화기 작업 전 주변 가연물과 인화성 증기를 확인하고, 화재감시자와 소화기를 두세요."
_GAS = "밀폐공간에 들어가기 전 산소·유해가스 농도를 측정하고 환기하세요."
_WATER = "물가·수조 작업에서는 구명조끼와 추락 방지 난간을 확인하세요."
_HEAT = "고온 작업에서는 쉬는 시간과 물·그늘을 확인하세요."
TYPE_CHECKS = {
    "떨어짐": "높이 2m 이상 작업 전 작업발판·안전난간과 안전대 부착설비를 확인하세요.",
    "끼임": "기계 정비·청소·이물 제거 전 운전을 멈추고 잠금·표지를 했는지 확인하세요.",
    "맞음": "인양물·적재물 아래 출입을 막고, 줄걸이와 적재 상태를 작업 전 확인하세요.",
    "깔림·뒤집힘": "지게차·굴착기 작업 반경의 출입을 막고, 유도자 배치와 경사지 전도 방지 조치를 확인하세요.",
    "부딪힘": "차량·건설기계 통로와 보행 통로를 나누고, 후진할 때 유도자와 경보장치를 확인하세요.",
    "무너짐": "굴착면·흙막이·적재물의 균열과 기울기를 작업 전 확인하고, 이상이 있으면 아래쪽 작업을 멈추세요.",
    "감전": "전기 작업 전 전원 차단·잠금과 검전을 확인하고, 임시 전선의 누전차단기 연결을 점검하세요.",
    "절단·베임·찔림": "절단기·회전날의 방호덮개가 달려 있는지 작업 전 확인하세요.",
    "폭발·파열": _FIRE, "화재": _FIRE, "화재·폭발": _FIRE,
    "중독": _GAS, "질식": _GAS, "중독·질식": _GAS,
    "빠짐·익사": _WATER, "익사": _WATER,
    "온열질환": _HEAT, "이상온도 접촉": _HEAT,
}
MIN_TOP = 2
# 건수 문장에 쓰는 짧은 이름입니다(홈 4칸 key 기준).
SHORT_LABELS = {"news": "뉴스", "siren": "사이렌", "law": "법령", "moel": "고용노동부"}


def _subject(word):
    last = word[-1] if word else ""
    return word + ("이" if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 else "가")


def weekly_focus(connection, target):
    """이번 주(보고 대상일까지 7일) 공개 사이렌에서 가장 많은 유형과 그 유형에서 확인할 것입니다(문턱 없는 주간 요약).

    전체 사이렌에는 미분류 건을 포함하고 유형 순위에서는 제외합니다. 전체 3건 이상, 단독 1위 2건 이상일 때만 씁니다.
    예: "이번 주 공개 사이렌 7건 중 떨어짐이 3건으로 가장 많고, 그중 2건이 지붕 작업이었습니다. 높이 2m 이상 작업 전 …를 확인하세요."
    """

    week_start = target - timedelta(days=WEEK_DAYS - 1)
    rows = connection.execute(
        """
        SELECT t.name, s.title, s.description
        FROM public.sirens s
        LEFT JOIN public.content c ON c.content_id = s.content_id
        LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
        CROSS JOIN LATERAL (
            SELECT COALESCE((c.content_date AT TIME ZONE 'Asia/Seoul')::date, s.published_date) AS day
        ) board
        WHERE board.day BETWEEN %s AND %s
        """,
        (week_start, target),
    ).fetchall()

    if len(rows) < MIN_WEEK:
        return None

    ranked = Counter(name for name, _, _ in rows if name).most_common()

    if not ranked:
        return None

    name, count = ranked[0]

    if count < MIN_TOP or (len(ranked) > 1 and ranked[1][1] == count):
        return None

    works = Counter(filter(None, (work_keyword(description, title) for kind, title, description in rows if kind == name)))
    work, work_count = works.most_common(1)[0] if works else (None, 0)
    fact = f"이번 주 공개 사이렌 {len(rows)}건 중 {_subject(name)} {count}건으로 가장 많"
    fact += f"고, 그중 {work_count}건이 {work} 작업이었습니다." if work_count >= MIN_SAME_WORK else "습니다."
    check = TYPE_CHECKS.get(name)
    return {"kind": "week", "text": f"{fact} {check}" if check else fact,
            "facts": {"sirens": len(rows), "accident_type": name, "count": count,
                      "work": work if work_count >= MIN_SAME_WORK else None, "work_count": work_count}}


def home_digest(insight, week, total, counts):
    """에이전트 화면 '오늘 소식 요약'의 큰 문장 하나입니다. 출력: {"kind", "text"}.

    insight(오늘의 인사이트) → week(weekly_focus) → counts(어제 소식 건수) → empty(소식 없음) 순서로 고릅니다.
    """

    if insight:
        return {"kind": "insight", "text": insight["text"]}
    if week:
        return {"kind": "week", "text": week["text"]}
    if total:
        parts = [f"{SHORT_LABELS.get(item['key'], item['label'])} {item['count']}" for item in counts if item["count"]]
        return {"kind": "counts", "text": f"어제 소식 {total}건: {' · '.join(parts)}"}
    return {"kind": "empty", "text": "어제 수집된 소식이 없습니다"}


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

