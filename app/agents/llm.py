"""에이전트의 모델 호출입니다.

요청 옵션은 리포트 초안(app/reports/daily/drafting.py)과 같은 규칙입니다. 추론 모델에는 temperature를 보내지 않고,
추론 토큰이 출력 한도를 다 쓰지 않도록 한도를 넉넉히 둡니다.
"""
import json

from openai import ContentFilterFinishReasonError, LengthFinishReasonError, OpenAI


DEFAULT_MODEL = "gpt-6-luna"
REASONING_MODEL_PREFIXES = ("gpt-5", "gpt-6", "o1", "o3", "o4")


class AgentModelError(RuntimeError):
    """모델이 쓸 수 있는 구조화 응답을 돌려주지 않았습니다."""


def is_reasoning_model(model):
    return model.startswith(REASONING_MODEL_PREFIXES)


def completion_options(model):
    if is_reasoning_model(model):
        return {"max_completion_tokens": 32000}

    return {"temperature": 0, "max_completion_tokens": 16000}


def make_client(model):
    return OpenAI(timeout=180 if is_reasoning_model(model) else 55, max_retries=1)


def parse_structured(client, model, system, payload, schema):
    """시스템 지시와 JSON 입력으로 구조화 응답을 받습니다.

    입력: client(OpenAI), model, system(지시문), payload(JSON으로 보낼 dict), schema(pydantic 모델)
    출력: schema 인스턴스. 응답이 비거나 출력 한도·콘텐츠 필터에 걸리면 AgentModelError를 냅니다.
    """

    try:
        response = client.chat.completions.parse(
            model=model, store=False, response_format=schema, **completion_options(model),
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)},
            ],
        )
    except LengthFinishReasonError as exc:
        raise AgentModelError("모델 응답이 출력 한도에 걸렸습니다.") from exc
    except ContentFilterFinishReasonError as exc:
        raise AgentModelError("모델 응답이 콘텐츠 필터에 걸렸습니다.") from exc

    parsed = response.choices[0].message.parsed

    if parsed is None:
        raise AgentModelError("모델이 구조화 응답을 돌려주지 않았습니다.")

    return parsed
