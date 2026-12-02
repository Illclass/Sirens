"""홈 'AI 전체 요약'의 오늘의 이슈를 코드로 고릅니다. 모델은 고르지 않고 문장만 씁니다.

- 사고(사이렌·중대재해 뉴스): 원문에서 사망·부상 인원을 뽑아 등급을 매깁니다. 사망 2명 이상 A, 1명 B, 나머지 C.
- 처벌(1심 이상 판결 기사): 피고인별 처분에서 형량을 뽑습니다. 실형 A, 징역·금고 집행유예 또는 벌금 1억 원 이상 B,
  나머지 벌금 C. 송치·기소·구형은 아직 처벌 결과가 없어 후보에서 뺍니다. 무죄만 있으면 후보가 아닙니다.
- 사고와 처벌이 둘 다 A면 2건(사고 먼저), 아니면 더 무거운 1건(같은 등급이면 사고)을 고릅니다.
- 사고·처벌이 하나도 없는 날은 발행일 기준 의견 제출 마감이 3일 이내인 입법·행정예고 중 마감이 가장 가까운 1건입니다.
"""
import re
from datetime import date

from app.news.verdicts import COURT_STAGES
from app.reports.daily.evidence import VERDICT_FEED

DEADLINE_DAYS = 3
FINE_TIER_B = 100_000_000
TIERS = ("A", "B", "C")
ISSUE_TEXT_CHARS = 700

_KOREAN_COUNTS = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_COUNT = r"(\d+|" + "|".join(sorted(_KOREAN_COUNTS, key=len, reverse=True)) + r")\s*명"
# 인원 뒤가 주격·보조사·공백·구두점일 때만 그 인원의 결과로 봅니다('동료 2명과 … 사망'은 2명이 사망한 것이 아님).
_SUBJECT = r"(?=[이은는도가의\s,.)]|$)"
# '2명이 추락하여 사망', '2명 차량 사이 끼여 숨져'처럼 인원과 결과 사이에 낱말 네 개까지 허용합니다.
# 사이 낱말에는 숫자와 '명'을 넣지 않아 '2명이 다치고 한 명이 숨져'의 2명을 사망으로 잇지 않습니다.
_GAP = r"(?:이|은|는|도|가|의)?(?:\s*[^\s\d,.·()명]+){0,4}?\s*"
_DEATH = r"(?:사망|숨[지진졌져])"
_INJURY = r"(?:중경상|부상|다치|다쳐|다쳤|중상|경상|상해|화상)"
DEATHS = (re.compile(_COUNT + _SUBJECT + _GAP + _DEATH), re.compile(r"(?:사망자?|숨진\s*사람)\s*(?:은|는|이|가)?\s*" + _COUNT))
INJURIES = (re.compile(_COUNT + _SUBJECT + _GAP + _INJURY), re.compile(r"(?:부상자?|중상자?|경상자?)\s*(?:은|는|이|가)?\s*" + _COUNT))
FATAL = re.compile(_DEATH)
# '올해 사망자 120명'처럼 다른 사고를 합친 통계는 이 사고의 피해 인원이 아닙니다.
_AGGREGATE = re.compile(r"올해|누적|연간|지난해|작년|전국|매년|한\s*해|통계|평균")

_TERM = r"((?:\d+\s*년)?\s*(?:\d+\s*(?:개월|월))?)"
PRISON = re.compile(r"(징역|금고)\s*" + _TERM)
PROBATION = re.compile(r"집행\s*유예\s*" + _TERM)
FINE = re.compile(r"벌금(?:형)?\s*(\d[\d,]*(?:\s*[억천백만]\s*[\d,]*)*)\s*원")


def casualties(text):
    """원문에서 (사망, 부상) 인원을 뽑습니다. 숫자 없이 '사망'·'숨진'만 있으면 사망 1명으로 봅니다.

    '사망 0명'처럼 인원이 적혀 있으면 그 값을 씁니다(0명도 사망 낱말로 1명이 되지 않음).
    """

    text = text or ""

    def most(patterns):
        found = [_count(match.group(1)) for pattern in patterns for match in pattern.finditer(text)
                 if not _AGGREGATE.search(text[max(0, match.start() - 12):match.start()])]
        return max(found, default=None)

    deaths = most(DEATHS)
    return (int(bool(FATAL.search(text))) if deaths is None else deaths), most(INJURIES) or 0


def _count(value):
    return int(value) if value.isdigit() else _KOREAN_COUNTS[value]


def _months(term):
    years = re.search(r"(\d+)\s*년", term or "")
    months = re.search(r"(\d+)\s*(?:개월|월)", term or "")
    return (int(years.group(1)) * 12 if years else 0) + (int(months.group(1)) if months else 0)


def _term(months):
    years, rest = divmod(months, 12)
    return " ".join(filter(None, (f"{years}년" if years else "", f"{rest}개월" if rest else "")))


def won(text):
    """'2억5000만', '1천500만', '2,000만', '20억' 같은 금액을 원 단위 정수로 바꿉니다."""

    text = re.sub(r"[\s,]", "", text)
    eok, _, rest = text.rpartition("억")
    total = _small(eok) * 10 ** 8 if eok else 0

    if rest.endswith("만"):
        return total + _small(rest[:-1]) * 10 ** 4

    return total + _small(rest)


def _small(text):
    value, number = 0, ""

    for char in text:
        if char.isdigit():
            number += char
        elif char in "천백":
            value += int(number or 1) * (1000 if char == "천" else 100)
            number = ""

    return value + int(number or 0)


def _won_label(amount):
    if amount < 10 ** 4:
        return f"{amount:,}원"

    eok, rest = divmod(amount, 10 ** 8)
    man = rest // 10 ** 4
    return "".join(filter(None, (f"{eok}억" if eok else "", f"{man}만" if man else ""))) + " 원"


def penalty(outcome):
    """피고인 한 명의 처분에서 형량을 뽑습니다. 처벌이 없으면(무죄·구형 등) None입니다."""

    if not outcome or "구형" in outcome:
        return None

    fine = max((won(amount) for amount in FINE.findall(outcome)), default=0)
    prison = next((match for match in PRISON.finditer(outcome) if _months(match.group(2))), None)

    if prison:
        probation = PROBATION.search(outcome, prison.end())
        return {"rank": 2 if probation else 3, "kind": prison.group(1), "months": _months(prison.group(2)),
                "probation": _months(probation.group(1)) if probation else 0, "fine": fine}

    return {"rank": 1, "kind": "벌금", "months": 0, "probation": 0, "fine": fine} if fine else None


def verdict_severity(verdict):
    """판결 기사 하나의 가장 무거운 처벌과 등급, 화면 핵심 수치. 1심 이상이 아니거나 처벌이 없으면 None입니다."""

    if not verdict or verdict.get("stage") not in COURT_STAGES:
        return None

    found = [value for item in verdict.get("defendants") or [] if (value := penalty(item.get("outcome")))]

    if not found:
        return None

    worst = max(found, key=lambda value: (value["rank"], value["months"], value["probation"], value["fine"]))
    fine = max(value["fine"] for value in found)
    tier = "A" if worst["rank"] == 3 else "B" if worst["rank"] == 2 or fine >= FINE_TIER_B else "C"

    if worst["rank"] == 3:
        highlight = f"{worst['kind']} {_term(worst['months'])}"
    elif worst["rank"] == 2:
        # '징역 1년 집행유예 확정'처럼 유예 기간이 없으면 기간 없이 씁니다.
        highlight = " ".join(filter(None, (f"{worst['kind']} {_term(worst['months'])}·집행유예",
                                           _term(worst["probation"]))))
    else:
        highlight = f"벌금 {_won_label(fine)}"

    return {"tier": tier, "order": (worst["rank"], worst["months"], worst["probation"], fine), "highlight": highlight}


def accident_candidates(items):
    """전사 브리핑의 사이렌·중대재해 뉴스에서 사고 후보를 만듭니다(브리핑 순서 유지).

    판결·기소 기사도 브리핑의 중대재해 뉴스에 실리지만 지난 사고의 처벌 소식이라 사고 후보에서 뺍니다(처벌 후보로 봅니다).
    """

    candidates = []

    for index, item in enumerate(items):
        if item["section"] not in ("siren", "news") or item.get("feed") == VERDICT_FEED:
            continue

        deaths, injuries = casualties(item["text"])
        tier = "A" if deaths >= 2 else "B" if deaths == 1 else "C"
        highlight = ", ".join(filter(None, (f"사망 {deaths}명" if deaths else "",
                                            f"부상 {injuries}명" if injuries else ""))) or None
        candidates.append({
            "type": "accident", "tier": tier, "highlight": highlight,
            "order": (TIERS.index(tier), -deaths, -injuries, _negated_day(item.get("accident_date")), index),
            **_source(item), "text": item["text"], "brief": item["summary"],
        })

    return candidates


def penalty_candidates(evidence, target_date):
    """보고 대상일에 보도된 1심 이상 판결 기사에서 처벌 후보를 만듭니다."""

    candidates = []

    for key, record in evidence.items():
        if record.get("feed") != VERDICT_FEED or str(record.get("published_date")) != target_date.isoformat():
            continue

        verdict = record.get("verdict_news") or {}

        if not (severity := verdict_severity(verdict)):
            continue

        deaths = max((casualties(item.get("casualties"))[0] for item in verdict.get("accidents") or []), default=0)
        outcomes = "\n".join(f"{item.get('role')}: {item.get('outcome')}" for item in verdict.get("defendants") or [])
        # 판결 근거 대목은 최대 1100자라 모델 입력 길이(ISSUE_TEXT_CHARS)에서 잘릴 수 있어 형량 목록을 앞에 둡니다.
        text = "\n".join(filter(None, (outcomes, record.get("body_excerpt"))))
        candidates.append({
            "type": "penalty", "tier": severity["tier"], "highlight": severity["highlight"],
            "order": (TIERS.index(severity["tier"]), *(-value for value in severity["order"]), -deaths, key),
            "evidence_id": key, "content_id": record.get("content_id"), "siren_id": None,
            "source_url": record.get("source_url"), "title": record.get("title") or "", "text": text,
            "brief": record.get("body_excerpt") or record.get("title") or "",
        })

    return candidates


def deadline_candidates(evidence, as_of):
    """발행일 기준 의견 제출 마감이 DEADLINE_DAYS일 이내로 남은 입법·행정예고입니다."""

    candidates = []

    for key, record in evidence.items():
        end = record.get("opinion_end_date")

        if not end or not record.get("deadline_not_elapsed"):
            continue

        days = (date.fromisoformat(str(end)) - as_of).days

        if not 0 <= days <= DEADLINE_DAYS:
            continue

        text = "\n".join(filter(None, (record.get("purpose"), record.get("major_changes"), record.get("body_excerpt"))))
        candidates.append({
            "type": "deadline", "tier": None, "highlight": "오늘 의견 마감" if days == 0 else f"의견 마감 D-{days}",
            "deadline": str(end), "order": (days, record.get("title") or "", key),
            "evidence_id": key, "content_id": record.get("content_id"), "siren_id": None,
            "source_url": record.get("source_url"), "title": record.get("title") or "", "text": text,
            "brief": text or record.get("title") or "",
        })

    return candidates


def select_issues(accidents, penalties, deadlines):
    """사고·처벌이 둘 다 A면 2건, 아니면 더 무거운 1건. 둘 다 없으면 마감 임박 예고 1건, 그것도 없으면 빈 목록입니다."""

    best = [min(group, key=lambda item: item["order"]) for group in (accidents, penalties) if group]

    if len(best) == 2 and best[0]["tier"] == best[1]["tier"] == "A":
        picked = best
    elif best:
        picked = [min(best, key=lambda item: (TIERS.index(item["tier"]), item["type"] != "accident"))]
    elif deadlines:
        picked = [min(deadlines, key=lambda item: item["order"])]
    else:
        picked = []

    return [{key: value for key, value in item.items() if key != "order"}
            | {"text": item["text"][:ISSUE_TEXT_CHARS]} for item in picked]


def _source(item):
    return {key: item.get(key) for key in ("evidence_id", "content_id", "siren_id", "source_url", "title")}


def _negated_day(value):
    """최근 날짜가 앞에 오도록 정렬 키를 뒤집습니다. 날짜가 없으면 맨 뒤입니다."""

    try:
        return -date.fromisoformat(str(value)).toordinal()
    except (TypeError, ValueError):
        return 0
