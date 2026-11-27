"""수집 파이프라인의 OpenAI 모델과 요청 옵션."""

COLLECTION_MODEL = "gpt-6-luna"


def collection_chat_options(model):
    """Luna는 추론을 끄고, 기존 비교 모델에는 temperature 0을 사용합니다."""

    if model == COLLECTION_MODEL:
        return {"reasoning_effort": "none"}

    return {"temperature": 0}
