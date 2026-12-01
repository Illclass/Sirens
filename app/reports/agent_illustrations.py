"""사고마다 보여줄 그림을 고릅니다(모델 없음, 미리 만든 그림 세트).

그림 파일(webp)은 인프라가 S3에 올리고, 그 기본 주소를 배치 서버 환경변수 ILLUSTRATION_BASE_URL에 넣습니다.
배치는 그림 이름만 골라 주소를 붙입니다. 값이 없으면 그림을 싣지 않습니다(화면은 그림 자리를 숨김).

고르는 순서: ① 사이렌 기인물에 그림의 묶는 단어가 있으면 그 장비 그림 ② 사고 설명의 작업 단어(agent_patterns.work_keyword)
③ 재해유형별 기본 그림 ④ 일반 그림. 같은 장비 그림이 여럿이면(지게차 부딪힘·지게차 넘어짐) 재해유형이 같은 것을 고릅니다.
그림 목록은 agent_illustrations.json(그림을 바꾸면 파일 이름의 -v 번호를 올림)입니다.
"""
import json
import os
from pathlib import Path

from app.reports.agent_patterns import work_keyword

ILLUSTRATIONS = json.loads((Path(__file__).with_name("agent_illustrations.json")).read_text(encoding="utf-8"))["items"]
BASE_URL_ENV = "ILLUSTRATION_BASE_URL"
# 사이렌 재해유형 → 유형별 기본 그림. 없는 유형은 일반 그림입니다.
TYPE_DEFAULTS = {"떨어짐": "fall", "끼임": "caught", "깔림·뒤집힘": "crush", "맞음": "struck", "부딪힘": "hit",
                 "감전": "electric_default", "무너짐": "collapse", "폭발·파열": "explosion", "화재·폭발": "explosion"}
GENERAL = "general"
_BY_CODE = {item["code"]: item for item in ILLUSTRATIONS}
_EQUIPMENT = [item for item in ILLUSTRATIONS if item["kind"] == "equipment"]


def _matching(text, accident_type):
    """text에 묶는 단어가 든 장비 그림 중 하나입니다. 긴 단어가 먼저, 재해유형이 같은 그림이 먼저입니다."""

    if not text:
        return None

    found = [(len(word), item["accident_type"] == accident_type, item) for item in _EQUIPMENT
             for word in item["words"] if word in text]
    return max(found, key=lambda match: match[:2])[2] if found else None


def choose_illustration(case):
    """사고 dict(cause_object, description, title, accident_type)에 맞는 그림 항목과 고른 방법입니다."""

    kind = case.get("accident_type")
    item = _matching(case.get("cause_object"), kind)

    if item:
        return item, "cause_object"

    item = _matching(work_keyword(case.get("description"), case.get("title")), kind)

    if item:
        return item, "work_keyword"

    code = TYPE_DEFAULTS.get(kind)
    return (_BY_CODE[code], "accident_type") if code else (_BY_CODE[GENERAL], "general")


def illustration_for(case, base_url=None):
    """블록에 실을 그림 값 {"code", "name", "url", "matched_by"} 또는 None(기본 주소가 없을 때)입니다."""

    base_url = (base_url if base_url is not None else os.getenv(BASE_URL_ENV, "")).strip()

    if not base_url:
        return None

    item, matched_by = choose_illustration(case)
    return {"code": item["code"], "name": item["name"], "url": f"{base_url.rstrip('/')}/{item['file']}",
            "matched_by": matched_by}


def refresh_illustration(entry, base_url=None):
    """저장해 둔 사고 항목(블록의 cases[])의 그림을 지금 기본 주소로 다시 붙입니다.

    이미 고른 그림이 있으면 그 그림을 그대로 쓰고 주소만 새로 만듭니다(처음엔 기인물까지 보고 골랐으므로).
    그림이 없던 항목(주소가 없던 때 만든 보고서)은 저장된 값만으로 고릅니다. 기인물·사고 설명은 저장돼 있지 않아
    원본 사이렌 제목과 보고서 제목·사고 개요를 함께 봅니다.
    """

    base_url = (base_url if base_url is not None else os.getenv(BASE_URL_ENV, "")).strip()

    if not base_url:
        return {**entry, "illustration": None}

    current = entry.get("illustration") or {}
    item = _BY_CODE.get(current.get("code"))

    if item:
        return {**entry, "illustration": {**current, "name": item["name"],
                                          "url": f"{base_url.rstrip('/')}/{item['file']}"}}

    report = entry.get("report") or {}
    summary = " ".join(sentence.get("text", "") for sentence in report.get("summary") or [])
    titles = " ".join(filter(None, (entry.get("title"), report.get("title"))))
    case = {"accident_type": entry.get("accident_type"), "title": titles, "description": summary}
    return {**entry, "illustration": illustration_for(case, base_url=base_url)}
