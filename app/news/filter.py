import json
from openai import OpenAI
from app.openai_models import COLLECTION_MODEL, collection_chat_options
from app.paths import ENV_FILE
from dotenv import load_dotenv




def filter_accident_news(news: list[dict]) -> list[dict]:
    """실제로 발생한 산업재해 사고 기사만 필터링"""

    if not news:
        return []

    load_dotenv(ENV_FILE)
    client = OpenAI()

    articles = [
        {
            "id": i,
            "title": item.get("title", ""),
            "description": item.get("description", "")
        }
        for i, item in enumerate(news)
    ]

    response = client.chat.completions.create(
        model=COLLECTION_MODEL,
        **collection_chat_options(COLLECTION_MODEL),
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "system",
                "content": """
당신은 산업재해 뉴스 기사 분류 전문가입니다.

입력된 기사들의 제목과 요약을 분석하여
실제 발생한 산업재해 사고사례만 선택하세요.

[1. 사고 기사 필터링]
- 실제 발생한 사망, 부상, 질식, 추락, 끼임, 감전 등 산업재해만 포함하세요.
- 실제 사고의 원인 조사, 수사, 재판을 다룬 기사도 포함하세요.
- 안전교육, 모의훈련, 예방 캠페인, 정책 발표는 제외하세요.
- 사고 발생 여부가 불확실한 기사는 제외하세요.

[2. 동일 사고 중복 제거]
- 서로 다른 언론사가 같은 사고를 보도한 경우 하나만 남기세요.
- 사고 발생 장소, 발생 시점, 사고 유형, 피해 인원 등을 비교하세요.
- 기사 제목이 달라도 동일 사고라면 중복으로 판단하세요.
- 동일 사고의 후속 보도도 중복으로 처리하세요.
- 동일 사고라면 사고 경위가 가장 구체적인 기사 하나를 선택하세요.
- 동일 사고라는 근거가 부족하면 서로 다른 사고로 유지하세요.

[3. 반환 형식]
- 실제 사고 기사만 선택하고 동일 사고 중복을 제거하세요.
- 선택된 기사 ID만 JSON 형식으로 반환하세요.
- 예시: {"selected_ids": [0, 3, 7]}
"""
            },
            {
                "role": "user",
                "content": json.dumps(
                    articles,
                    ensure_ascii=False
                )
            }
        ]
    )

    result = json.loads(response.choices[0].message.content)

    selected_ids = {
        i for i in result.get("selected_ids", [])
        if type(i) is int and 0 <= i < len(news)
    }

    return [
        item for i, item in enumerate(news)
        if i in selected_ids
    ]
