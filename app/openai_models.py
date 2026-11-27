"""수집 파이프라인의 OpenAI 모델과 요청 옵션."""

COLLECTION_MODEL = "gpt-6-luna"


def is_collection_model(model):
    """수집 모델의 별칭과 날짜가 붙은 스냅샷을 같은 계열로 판별합니다."""

    return model == COLLECTION_MODEL or model.startswith(f"{COLLECTION_MODEL}-")


def collection_chat_options(model):
    """Luna는 추론을 끄고, 기존 비교 모델에는 temperature 0을 사용합니다."""

    if is_collection_model(model):
        return {"reasoning_effort": "none"}

    return {"temperature": 0}
