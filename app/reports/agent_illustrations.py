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
    """사고 dict(cause_object, description, title, accident_type)에 맞는 그림 항목과 고른 방법입니다.

    장비 그림은 사고 장면까지 그려져 있어, 장비는 맞아도 사고 유형이 다르면(판넬 깔림 사고에 '판넬 설치 중 떨어짐')
    틀린 장면이 됩니다. 그래서 유형별 기본 그림이 있는 사고는 재해유형이 같은 장비 그림만 쓰고, 없으면 기본 그림을 씁니다.
    기본 그림이 없는 유형(질식·중독·화재 등)은 장비 그림을 그대로 씁니다.
    """

    kind = case.get("accident_type")
    default = TYPE_DEFAULTS.get(kind)

    def fits(item):
        return item is not None and (default is None or item["accident_type"] == kind)

    item = _matching(case.get("cause_object"), kind)

    if fits(item):
        return item, "cause_object"

    work_item = _matching(work_keyword(case.get("description"), case.get("title")), kind)

    if fits(work_item):
        return work_item, "work_keyword"

    if default:
        return _BY_CODE[default], "accident_type"

    found = item or work_item
    return (found, "cause_object" if item else "work_keyword") if found else (_BY_CODE[GENERAL], "general")


def _base(base_url):
    return (base_url if base_url is not None else os.getenv(BASE_URL_ENV, "")).strip().rstrip("/")


def _value(item, matched_by, base):
    return {"code": item["code"], "name": item["name"], "url": f"{base}/{item['file']}", "matched_by": matched_by}


def illustration_for(case, base_url=None):
    """블록에 실을 그림 값 {"code", "name", "url", "matched_by"} 또는 None(기본 주소가 없을 때)입니다."""

    base = _base(base_url)

    if not base:
        return None

    item, matched_by = choose_illustration(case)
    return _value(item, matched_by, base)


def illustration_fields(case, base_url=None):
    """사고 항목에 넣을 그림 필드입니다. illustration_code는 주소가 없어도 늘 남겨, 나중에 주소가 생기면
    처음 고른 그림(기인물까지 보고 고른 것)을 그대로 되살립니다. illustration은 주소가 있을 때만 채웁니다."""

    item, matched_by = choose_illustration(case)
    base = _base(base_url)
    return {"illustration_code": item["code"], "illustration": _value(item, matched_by, base) if base else None}


def refresh_illustration(entry, base_url=None):
    """저장해 둔 사고 항목(블록의 cases[])의 그림을 지금 기본 주소로 다시 붙입니다.

    처음 고른 그림(illustration_code, 없으면 illustration.code)이 있으면 그 그림을 그대로 쓰고 주소만 새로 만듭니다.
    둘 다 없는 옛 항목만 저장된 값(재해유형, 보고서 제목·사고 개요)으로 다시 고릅니다.
    """

    base = _base(base_url)
    current = entry.get("illustration") or {}
    item = _BY_CODE.get(entry.get("illustration_code") or current.get("code"))

    if item is None:
        report = entry.get("report") or {}
        summary = " ".join(sentence.get("text", "") for sentence in report.get("summary") or [])
        titles = " ".join(filter(None, (entry.get("title"), report.get("title"))))
        item, matched_by = choose_illustration({"accident_type": entry.get("accident_type"), "title": titles,
                                                "description": summary})
    else:
        matched_by = current.get("matched_by") if current.get("code") == item["code"] else "stored"

    return {**entry, "illustration_code": item["code"],
            "illustration": _value(item, matched_by or "stored", base) if base else None}
