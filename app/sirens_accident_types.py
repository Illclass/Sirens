"""원문을 바꾸지 않고 DB 재해유형 후보에 제한적으로 매칭합니다."""
import re

from app.sirens_processing import RecordError


def match_accident_type(value, candidates):
    if not isinstance(value, str):
        raise RecordError("unregistered_accident_type")
    # DB에 원문과 같은 이름이 있다면 그 항목을 우선합니다.
    if value in candidates:
        return value
    label = value.strip()
    if label in candidates:
        return label
    estimated = re.fullmatch(r"([^()]+?)\s*\(\s*추정\s*\)", label)
    if estimated:
        base = estimated[1].strip()
        if base in candidates:
            return base
    # 다른 괄호·복수 분류·유사어는 임의로 정규화하지 않습니다.
    raise RecordError("unregistered_accident_type")
