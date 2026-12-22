
import json
import os
import re
from datetime import date, time
from pathlib import Path

from app.openai_models import COLLECTION_MODEL, collection_chat_options
from app.paths import DATA_DIR, ENV_FILE
from app.sirens.processing import RecordError
from app.sirens.accident_types import match_accident_type
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field, field_validator
from app.ocr.validation import DescriptionFacts, QuotedValue, validated_facts


# 1. 최종 JSON 스키마
class SirenData(BaseModel):
    제목: str | None
    업종: str | None
    재해유형: str | None
    지역: str | None = Field(default=None, max_length=100)
    기인물: str | None = Field(default=None, max_length=200)
    사고날짜: str
    사고시간: str
    배포날짜: str
    배포시간: str
    내용: str | None
    예방대책: list[str] = Field(default_factory=list)

    @field_validator("사고날짜", "배포날짜")
    @classmethod
    def check_date(cls, value):
        if value is not None:
            date.fromisoformat(value)

        return value

    @field_validator("사고시간", "배포시간")
    @classmethod
    def check_time(cls, value):
        if value is not None:
            time.fromisoformat(value)

        return value


STATED_TIME = re.compile(r"(\d{1,2}:\d{2})\s*경")


class GroundedSirenData(SirenData):
    # 추출 근거는 응답 검증에만 사용하고 최종 JSON 필드에는 추가하지 않음
    지역근거: str | None = None
    기인물근거: str | None = None


# 2. LLM 프롬프트
SYSTEM_PROMPT = """
당신은 산업재해 사고사례 OCR 텍스트 구조화 담당자입니다.

OCR 결과를 분석하여 지정된 JSON 스키마로 변환하세요.

규칙:
1. 사고날짜와 배포날짜를 구분하세요.
2. 날짜는 YYYY-MM-DD, 시간은 HH:MM 형식으로 작성하세요.
3. OCR로 끊어진 단어와 문장을 연결하고, 문맥상 명백한 철자 오인식은 보정하세요.
   불확실한 고유명사나 사고 사실을 추측해서 바꾸지는 마세요.
   다음 교정 검토를 JSON 작성 전에 수행하세요.
   - 일반명사·동사·조사 조합이 한국어 문맥에 맞는지 문장 전체를 읽고 확인하세요.
   - 글자 모양이 비슷한 한두 음절의 오인식으로 비정상적인 단어가 된 경우,
     문맥상 명백한 정상 어휘로 반드시 고치세요. 오류 단어를 그대로 복사하지 마세요.
   - 같은 사고경위에서 반복되는 대상·물체의 명칭은 다른 출현 위치와 대조하세요.
     한 위치만 잘못 읽혔다면 문맥상 같은 대상을 가리키는 정상 명칭으로 통일하세요.
   - 문장 끝 마침표 등 누락된 기본 문장부호를 복원하세요.
   - 날짜·시각·수량·장소·사람 이름은 어휘 교정의 대상이 아닙니다.
     이 값과 사고 원인·피해·예방 조치의 사실은 임의로 변경하지 마세요.
4. 사고경위는 내용을 축약하지 않고 최대한 보존하세요.
5. 예방대책은 각각 독립된 배열 항목으로 작성하세요.
6. 업종과 재해유형은 이미지에 명시된 분류값을 최우선으로 사용하세요.
   - 업종 예시: 건설업, 제조업
   - 재해유형 예시: 무너짐, 떨어짐, 끼임, 깔림, 감전, 질식

7. "중대재해", "중대재해 사이렌", "사망", "부상"은
   재해유형으로 절대 사용하지 마세요.

   이미지에 재해유형이 명시되어 있다면 사고경위로 재분류하지 마세요.
   명시된 분류값이 없다면 사고경위를 바탕으로 분류하세요.
   분류가 불확실하면 null을 반환하세요.
8. 제목은 별도로 파일명에서 지정하므로 생성하지 마세요.
   제목은 null로 반환하세요.
9. 안전제일, 로고, 저작권 문구 등은 제외하세요.
10. 원문에 없는 사고 사실이나 예방대책은 생성하지 마세요.
11. 사고날짜·사고시간·배포날짜·배포시간은 필수입니다.
    앞단에서 검증한 OCR 일시를 그대로 사용하고 null로 반환하지 마세요.
    원문 요일이 달력과 다르더라도 원문 날짜나 요일을 임의로 바꾸지 마세요.
    그 밖의 판독할 수 없는 정보는 추측하지 말고 null로 반환하세요.
12. "내용"에는 사고 발생 날짜와 시간을 반드시 포함하세요.
    사고경위 원문이 "'26년 10월 26일(월) 09:15경"으로
    시작한다면 해당 부분을 삭제하지 말고 그대로 유지하세요.

13. "사고날짜", "사고시간" 필드에 날짜와 시간을 별도로
    추출하더라도 "내용"에서는 제거하지 마세요.

14. "내용"은 사고 발생일시부터 사고경위 마지막 문장까지
    사실·문장 순서·정보를 누락 없이 보존하세요.
    원문 보존은 OCR 오탈자를 그대로 유지하라는 뜻이 아닙니다.
    규칙 3의 명백한 철자 교정과 문장부호 복원을 적용하세요.
    날짜 표기를 YYYY-MM-DD로 변경하거나 요약하지 마세요.
15. "지역"은 사고경위에 명시된 발생 지역을 원문 표기로 추출하세요.
    시·군·구까지 명시됐으면 함께 추출하고 행정구역을 추정하거나 확장하지 마세요.
    "기인물"은 사고를 일으켰거나 사고에 직접 관여한 기계·설비·구조물·도구·물질입니다.
    배경에 언급된 장비가 아니라 사고의 사건 흐름에서 직접 관련된 대상을 고르세요.
    예를 들어 '사다리를 이용해 내려오던 중 떨어져'는 '사다리',
    '고소작업대에서 떨어져'는 '고소작업대', '철골 위에서 떨어져'는 '철골',
    '굴착기로 벽체 해체 중 벽체가 무너져 깔려'는 '벽체'입니다.
    '자루가 터지며 낙하하는 잔재물에 맞아'는 직접 충격을 가한 '잔재물'입니다.
    '작업 중 떨어져 사망'처럼 물체가 명시되지 않았으면 기인물은 null입니다.
    부정된 대상이나 작업 행위·사고 유형을 기인물로 고르지 마세요.
    확인할 수 없으면 null을 반환하고, 일반 지식으로 빈 값을 채우지 마세요.
16. "지역"·"기인물"은 최종 "내용"에 있는 연속된 문자열을 그대로 복사하세요.
    "지역근거"·"기인물근거"에는 값과 역할을 확인할 수 있는 "내용"의 연속된
    문구를 복사하세요. 근거가 없거나 후보 중 판단이 어려우면 해당 값과 근거는 null입니다.
    예방대책이나 업종만 보고 없는 물체를 추정하지 마세요.
"""


# 3. 공통 OCR 결과에서 텍스트 추출 (기존 저장 결과도 읽기 지원)
def extract_ocr_text(raw: dict) -> str:
    from app.ocr.local import ENGINE

    if raw.get("engine") == ENGINE:
        from app.ocr.validation import validated_document

        return validated_document(raw)["text"]

    texts = []

    for image in raw.get("images", []):
        if image.get("inferResult") != "SUCCESS":
            raise ValueError("OCR 처리 실패")

        fields = image.get("fields", [])

        for field in fields:
            text = field.get("inferText", "").strip()

            if text:
                texts.append(text)

    if not texts:
        raise ValueError("OCR 텍스트가 비어 있습니다.")

    return " ".join(texts)


# 4. LLM 구조화
def structure_ocr(raw: dict, *, accident_types: list[str] | None = None, model=COLLECTION_MODEL) -> SirenData:
    ocr_text = extract_ocr_text(raw)

    if accident_types is None:
        from app.db.sirens.lookup import open_siren_database, load_accident_types

        with open_siren_database() as connection:
            accident_types = list(load_accident_types(connection))

    if not accident_types:
        raise RecordError("empty_accident_types")

    prompt = SYSTEM_PROMPT + (
        "\n재해유형 허용 목록(DB 기준): "
        + json.dumps(accident_types, ensure_ascii=False)
        + "\n앞의 예시보다 이 목록이 우선합니다. 목록의 값을 정확히 사용하세요. "
        "원문 재해유형에 '(추정)'이 붙었다면 그 표시를 유지하세요. "
        "'(추정)'을 제외한 기본 분류가 목록에 있어야 합니다. "
        "사고경위의 추정 표현도 삭제하거나 확정 표현으로 바꾸지 마세요. "
        "일치하는 기본 분류가 없거나 분류 자체를 판단할 수 없으면 null을 반환하세요."
    )
    load_dotenv(ENV_FILE)

    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])

    response = client.chat.completions.parse(
        model=model,
        **collection_chat_options(model),
        messages=[
            {
                "role": "system",
                "content": prompt,
            },
            {
                "role": "user",
                "content": ocr_text,
            },
        ],
        response_format=GroundedSirenData,
    )

    result = response.choices[0].message.parsed

    if result is None or not result.내용 or not result.예방대책:
        raise ValueError("사고경위 또는 예방대책 누락")

    # 내용 첫머리의 사고 시각이 구조화한 사고시간과 다르면 다른 사고의 문장이 섞인 것이므로 저장하지 않습니다.
    # 예: 장수군 12:50 사고 카드의 내용이 안양시 14:10 사고 문장으로 저장된 경우(2025-02-24 게시분)
    stated = STATED_TIME.search(result.내용)

    if stated and result.사고시간 and time.fromisoformat(stated[1].zfill(5)) != time.fromisoformat(result.사고시간):
        raise ValueError(f"내용의 사고 시각({stated[1]})이 구조화 사고시간({result.사고시간})과 다릅니다")

    match_accident_type(result.재해유형, accident_types)

    # 새 데이터도 내용에 값과 근거가 실제로 있는 경우에만 저장
    facts = validated_facts(result.내용, DescriptionFacts(
        region=QuotedValue(value=result.지역, quote=getattr(result, "지역근거", None)),
        cause_object=QuotedValue(value=result.기인물, quote=getattr(result, "기인물근거", None)),
    ))
    result = SirenData.model_validate(result.model_dump())
    result.지역 = facts["지역"]
    result.기인물 = facts["기인물"]

    from app.ocr.local import ENGINE

    if raw.get("engine") == ENGINE:
        from app.ocr.validation import validated_document

        expected_dates = validated_document(raw)["dates"]

        for key, expected in expected_dates.items():
            if getattr(result, key) != expected:
                raise ValueError(f"구조화 {key}가 검증된 OCR 일시와 다릅니다: {expected}")

    # 이미지 파일명을 제목으로 지정
    result.제목 = Path(raw["images"][0]["name"]).stem

    return result


# 5. 실행 및 저장
if __name__ == "__main__":
    input_path = DATA_DIR / "sirens/local_raw.json"
    output_path = DATA_DIR / "sirens/local_structured.json"

    raw = json.loads(input_path.read_text(encoding="utf-8"))

    result = structure_ocr(raw)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    output_path.write_text(
        result.model_dump_json(indent=2),
        encoding="utf-8",
    )

    print(result.model_dump_json(indent=2))
    print(f"\n저장 완료: {output_path}")
