
import json
import os
from datetime import date, time
from pathlib import Path

from app.paths import DATA_DIR, ENV_FILE
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field, field_validator



# 1. 최종 JSON 스키마
class SirenData(BaseModel):
    제목: str | None
    업종: str | None
    재해유형: str | None
    사고날짜: str | None
    사고시간: str | None
    배포날짜: str | None
    배포시간: str | None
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


# 2. LLM 프롬프트
SYSTEM_PROMPT = """
당신은 산업재해 사고사례 OCR 텍스트 구조화 담당자입니다.

CLOVA OCR 결과를 분석하여 지정된 JSON 스키마로 변환하세요.

규칙:
1. 사고날짜와 배포날짜를 구분하세요.
2. 날짜는 YYYY-MM-DD, 시간은 HH:MM 형식으로 작성하세요.
3. OCR로 끊어진 단어와 문장을 자연스럽게 연결하세요.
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
11. 판독할 수 없는 정보는 추측하지 말고 null로 반환하세요.
12. "내용"에는 사고 발생 날짜와 시간을 반드시 포함하세요.
    사고경위 원문이 "'26년 10월 26일(월) 09:15경"으로
    시작한다면 해당 부분을 삭제하지 말고 그대로 유지하세요.

13. "사고날짜", "사고시간" 필드에 날짜와 시간을 별도로
    추출하더라도 "내용"에서는 제거하지 마세요.

14. "내용"은 사고 발생일시부터 사고경위 마지막 문장까지
    원문을 최대한 그대로 보존하세요.
    날짜 표기를 YYYY-MM-DD로 변경하거나 요약하지 마세요.
"""


# 3. CLOVA OCR 원본에서 텍스트 추출
def extract_ocr_text(raw: dict) -> str:
    texts = []

    for image in raw.get("images", []):
        if image.get("inferResult") != "SUCCESS":
            raise ValueError("CLOVA OCR 처리 실패")

        fields = image.get("fields", [])

        for field in fields:
            text = field.get("inferText", "").strip()

            if text:
                texts.append(text)

    if not texts:
        raise ValueError("OCR 텍스트가 비어 있습니다.")

    return " ".join(texts)


# 4. LLM 구조화
def structure_ocr(raw: dict) -> SirenData:
    ocr_text = extract_ocr_text(raw)
    load_dotenv(ENV_FILE)

    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])

    response = client.chat.completions.parse(
        model="gpt-4o-mini",
        temperature=0,
        messages=[
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": ocr_text,
            },
        ],
        response_format=SirenData,
    )

    result = response.choices[0].message.parsed

    if not result.내용 or not result.예방대책:
        raise ValueError("사고경위 또는 예방대책 누락")

    # 이미지 파일명을 제목으로 지정
    result.제목 = Path(raw["images"][0]["name"]).stem

    return result


# 5. 실행 및 저장
if __name__ == "__main__":
    input_path = DATA_DIR / "sirens/clova_raw.json"
    output_path = DATA_DIR / "sirens/clova_structured.json"

    raw = json.loads(input_path.read_text(encoding="utf-8"))

    result = structure_ocr(raw)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    output_path.write_text(
        result.model_dump_json(indent=2),
        encoding="utf-8",
    )

    print(result.model_dump_json(indent=2))
    print(f"\n저장 완료: {output_path}")
