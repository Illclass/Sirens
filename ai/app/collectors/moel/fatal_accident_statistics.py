"""중대재해 알림e의 재해조사 대상 사망사고 통계를 수집한다."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256

import requests


BASE_URL = "https://labor.moel.go.kr/sasttc/sasttc/"
TIMEOUT = 20


@dataclass(frozen=True)
class Period:
    kind: str
    year: int
    quarter: int | None = None

    def __post_init__(self):
        if not 2022 <= self.year <= 9999:
            raise ValueError("조사통계 대상 연도는 2022년부터입니다.")

        if self.kind == "provisional" and self.quarter in (1, 2, 3, 4):
            return

        if self.kind == "final" and self.quarter is None:
            return

        raise ValueError("잠정통계는 분기를 지정하고 확정통계는 연도만 지정하세요.")

    @property
    def start(self):
        return date(self.year, 1, 1)

    @property
    def end(self):
        month = 12 if self.quarter is None else self.quarter * 3
        return date(self.year, month, monthrange(self.year, month)[1])

    @property
    def source_url(self):
        page = "prv" if self.kind == "provisional" else "conf"
        return f"{BASE_URL}{page}_sttc_detail.do"


@dataclass(frozen=True)
class Statistic:
    dimension: str
    scope: str
    category_code: str
    category_name: str
    is_total: bool
    accident_count: int
    fatality_count: int
    response_sha256: str


@dataclass(frozen=True)
class Collection:
    period: Period
    collected_at: datetime
    rows: tuple[Statistic, ...]
    responses: tuple[tuple[str, bytes], ...] = ()


# 같은 집계를 다른 분류 기준으로 제공하는 표의 키는 각각 유지한다.
TABLES = {
    "all": (
        ("sdList", "region", "province"),
    ),
    "idst": (
        ("tpbizList", "industry", "accident_industry"),
        ("ksicList", "industry", "economic_activity"),
    ),
    "ocrnStle": (
        ("totalList", "accident_type", "all"),
        ("cnstrList", "accident_type", "construction"),
        ("mnfctList", "accident_type", "manufacturing"),
        ("otherList", "accident_type", "other"),
    ),
    "scle": (
        ("cnstrList", "size", "construction_contract_amount"),
        ("cnstrWccList", "size", "construction_employee_count"),
        ("mnfctList", "size", "manufacturing_employee_count"),
        ("otherList", "size", "other_employee_count"),
    ),
}


def _request(session, period, group):
    # 화면이 발급받은 공개 세션 토큰을 사용한다. 조회 후 토큰이 바뀔 수 있다.
    session.cookies.clear()
    session.get(period.source_url, timeout=TIMEOUT).raise_for_status()
    token = session.cookies.get("csrfsasttc")

    if not token:
        raise ValueError("알림e에서 조회 세션 토큰을 받지 못했습니다.")

    endpoint = "conf" if group == "all" and period.kind == "final" else "prv"
    response = session.post(
        f"{BASE_URL}{endpoint}_sttc_data.do",
        json={
            "year": str(period.year),
            "month": "13" if period.quarter is None else f"{period.quarter * 3:02d}",
            "gubun": group,
            "secondGubun": "",
            "thirdGubun": "",
            "fourthGubun": "",
        },
        headers={"csrfsasttc": token, "Referer": period.source_url, "X-Requested-With": "XMLHttpRequest"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()

    if not isinstance(payload, dict) or payload.get("RETCODE") == "99" or payload.get("error"):
        raise ValueError(f"알림e {group} 조회에 실패했습니다.")

    return payload, response.content


def _counts(raw):
    counts = raw.get("thisYearIcdnCnt"), raw.get("thisYearDcsdCnt")

    if any(type(value) is not int or value < 0 for value in counts) or counts[0] > counts[1]:
        raise ValueError("알림e 통계의 발생건수 또는 사망자수 형식이 잘못되었습니다.")

    return counts


def _read_table(payload, digest, key, dimension, scope):
    table = payload.get(key)

    if not isinstance(table, list) or len(table) < 2:
        raise ValueError(f"알림e {dimension}/{scope} 표에 상세 행이 없습니다.")

    rows = []
    seen = set()

    for raw in table:
        code, name = raw.get("sttcClsCd"), raw.get("sttcClsNm")

        if not isinstance(code, str) or not code or not isinstance(name, str) or not name.strip():
            raise ValueError(f"알림e {dimension}/{scope} 분류 코드 또는 명칭이 누락됐습니다.")

        if code in seen:
            raise ValueError(f"알림e {dimension}/{scope} 분류 코드가 중복됐습니다.")

        if scope == "province" and len(code) != 2:
            raise ValueError("알림e 시·도 표에 다른 행정구역 단위가 포함됐습니다.")

        seen.add(code)
        rows.append(Statistic(dimension, scope, code, name.strip(), code == "00", *_counts(raw), digest))

    total = next((row for row in rows if row.is_total), None)

    if total is None:
        raise ValueError(f"알림e {dimension}/{scope} 총계가 없습니다.")

    detail = [row for row in rows if not row.is_total]

    if (sum(row.accident_count for row in detail), sum(row.fatality_count for row in detail)) != (
        total.accident_count, total.fatality_count
    ):
        raise ValueError(f"알림e {dimension}/{scope} 상세 합과 총계가 다릅니다.")

    return rows, (total.accident_count, total.fatality_count)


def collect(period):
    collected_at = datetime.now(timezone.utc)
    rows = []
    totals = {}
    responses = []
    with requests.Session() as session:
        for group, tables in TABLES.items():
            payload, raw = _request(session, period, group)
            digest = sha256(raw).hexdigest()
            responses.append((group, raw))

            if group == "all":
                published = payload.get("totList")

                if not isinstance(published, list) or len(published) != 1 or _counts(published[0]) == (0, 0):
                    raise ValueError("전국 총계를 확인할 수 없습니다. 해당 기간 공표 여부를 확인하세요.")

                national = _counts(published[0])

            for key, dimension, scope in tables:
                table_rows, totals[scope] = _read_table(payload, digest, key, dimension, scope)
                rows.extend(table_rows)

    if any(totals[scope] != national for scope in ("province", "accident_industry", "economic_activity", "all")):
        raise ValueError("알림e 전국 분류별 총계가 일치하지 않습니다.")
    # 일부 과거 공표본은 건설업 사고가 있어도 근로자 수 규모표 전체를 0으로 반환한다.
    construction_employee_scope = "construction_employee_count"

    if totals[construction_employee_scope] != totals["construction"]:
        if totals[construction_employee_scope] != (0, 0):
            raise ValueError("알림e 건설업 유형·근로자 수 규모 총계가 일치하지 않습니다.")

        rows = [row for row in rows if row.scope != construction_employee_scope]

    for scope in ("manufacturing", "other"):
        if totals[f"{scope}_employee_count"] != totals[scope]:
            raise ValueError(f"알림e {scope} 유형·규모 총계가 일치하지 않습니다.")

    if totals["construction_contract_amount"] != totals["construction"]:
        raise ValueError("알림e 건설업 공사금액·유형 총계가 일치하지 않습니다.")

    if tuple(map(sum, zip(totals["construction"], totals["manufacturing"], totals["other"]))) != national:
        raise ValueError("알림e 업종별 재해유형 총계의 합이 전국 총계와 다릅니다.")

    return Collection(period, collected_at, tuple(rows), tuple(responses))
