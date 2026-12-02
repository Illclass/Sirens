"""쪽수 한도 안에서 심층 분석 분량을 먼저 배정할 항목의 순서를 정합니다.

기준은 routing.json의 analysis_priority에 적힌 순서이며, 기준마다 아래 함수가 비교 값을 만듭니다(작을수록 먼저).
리포트 원문(공식 사고 설명, 유사 사고, 공식 기한)과 분석 결과(새 의무)만 쓰고 모델 판단을 새로 하지 않습니다.
"""
import re
from datetime import date


DEATHS = re.compile(r"(\d+)\s*명\s*사망")
INJURIES = re.compile(r"(\d+)\s*명\s*(?:부상|중상|경상)")
GROUP_RANK = {"primary": 0, "references": 1, "review": 2}
REPEAT_DAYS = 365


def _date(value):
    if isinstance(value, date):
        return value

    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def casualties(record):
    """공식 사고 설명의 사망·부상 인원으로 만든 피해 점수(사망 1명 = 10). 인원이 없고 '사망'만 있으면 1명으로 봅니다."""

    text = record.get("description") or ""
    deaths = sum(int(number) for number in DEATHS.findall(text)) or (1 if "사망" in text else 0)
    injuries = sum(int(number) for number in INJURIES.findall(text))
    return deaths * 10 + injuries


def _recent_repeats(record, as_of):
    days = [_date(item.get("accident_date")) for item in record.get("similar_accidents", ())]
    return sum(1 for day in days if day and 0 <= (as_of - day).days <= REPEAT_DAYS)


CRITERIA = {
    "first_check": lambda c: 0 if c["first_check"] else 1,
    "primary": lambda c: GROUP_RANK.get(c["group"], 3),
    "casualties": lambda c: -casualties(c["record"]),
    "new_obligations": lambda c: -len(((c["analysis"] or {}).get("result") or {}).get("obligations", [])),
    "deadline": lambda c: (_date(c["record"].get("opinion_end_date")) - c["as_of"]).days
                          if c["record"].get("deadline_not_elapsed") and c["record"].get("opinion_end_date") else 10 ** 6,
    "recent_repeat": lambda c: -_recent_repeats(c["record"], c["as_of"]),
    "recent": lambda c: -(_date(c["record"].get("accident_date") or c["record"].get("published_date")) or date.min).toordinal(),
}


def analysis_order(report, evidence, analyses, policy, as_of):
    """심층 분석이 있는 항목의 근거 ID를 analysis_priority 순서로 돌려줍니다.

    입력: report(분야 리포트), evidence(근거 레코드), analyses(근거 ID별 분석), policy(analysis_priority), as_of(발행 기준일)
    출력: [근거 ID]. 기준이 모두 같으면 리포트 배정 순서를 따릅니다.
    """

    unknown = [rule["code"] for rule in policy["order"] if rule["code"] not in CRITERIA]

    if unknown:
        raise ValueError(f"알 수 없는 분석 우선순위 기준입니다: {', '.join(unknown)}")

    first_check = {item["evidence_id"] for item in report.get("priorities", [])}
    as_of = _date(as_of)
    candidates = []

    for group in GROUP_RANK:
        for item in report.get(group, []):
            key = item["evidence_id"]

            if key in analyses and key not in {candidate["key"] for candidate in candidates}:
                candidates.append({"key": key, "group": group, "record": evidence[key], "analysis": analyses[key],
                                   "first_check": key in first_check, "as_of": as_of})

    def sort_key(candidate):
        return tuple(CRITERIA[rule["code"]](candidate) for rule in policy["order"])

    return [candidate["key"] for candidate in sorted(candidates, key=sort_key)]
