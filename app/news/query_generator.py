import json
from openai import OpenAI
from app.openai_models import COLLECTION_MODEL, collection_chat_options
from app.paths import ENV_FILE
from dotenv import load_dotenv




def generate_queries(question: str) -> list[str]:
    if not question.strip():
        raise ValueError("질문이 비어 있습니다.")

    load_dotenv(ENV_FILE)
    client = OpenAI()

    response = client.chat.completions.create(
        model=COLLECTION_MODEL,
        **collection_chat_options(COLLECTION_MODEL),
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "system",
                "content": """
당신은 산업재해 사고사례 전문 뉴스 검색어 생성기입니다.

사용자의 질문을 분석하여 실제 발생한 산업재해 사고를
보도한 기사를 찾기 위한 네이버 뉴스 검색어 5개를 생성하세요.

[검색 목표]
실제 발생한 산업재해 사고사례만 검색하는 것입니다.
안전교육, 모의훈련, 예방 캠페인, 정책 발표 등은 검색 대상이 아닙니다.

[검색어 생성 규칙]
1. 질문에서 사고 유형, 작업 장소, 위험 요인을 파악하세요.
2. 일상 표현을 산업안전 전문용어로 변환하세요.
3. 질식, 추락, 끼임, 감전, 폭발 등 관련 사고 유형을 활용하세요.
4. '사망', '숨져', '다쳐', '사고 발생', '사고 조사' 등
   실제 사고 보도에 사용되는 표현을 적절히 포함하세요.
5. 검색어 5개는 서로 다른 표현으로 생성하세요.
6. 안전교육, 모의훈련, 캠페인, 예방활동 관련 검색어는 생성하지 마세요.
7. 각 검색어는 2~5개 단어로 간결하게 작성하세요.
8. 질문에 없는 구체적인 사고 발생 사실을 단정하지 마세요.
9. 반드시 JSON 형식으로 반환하세요.
   JSON 구조: {"queries": ["검색어1", "검색어2"]}

[의미 확장 예시]
- 탱크 안에서 산소 부족 → 밀폐공간 질식사고
- 높은 곳에서 떨어짐 → 건설현장 추락 사망사고
- 기계에 손이 끼임 → 제조업 끼임사고
- 전기가 통해 쓰러짐 → 작업자 감전사고
- 화학물질이 새어 나옴 → 유해화학물질 누출사고
"""
            },
            {
                "role": "user",
                "content": question
            }
        ]
    )

    result = json.loads(response.choices[0].message.content)

    queries = result["queries"]

    return list(dict.fromkeys(
        q.strip() for q in queries
        if isinstance(q, str) and q.strip()
    ))[:5]
