"""도구 인터페이스와 실행기입니다.

도구는 기존 모듈 함수를 감싸 인자를 검증하고 결과를 Evidence 목록으로 바꿉니다. 실행기는 도구 실패를
에이전트 전체 실패로 만들지 않고 조사 기록에 오류로 남겨, 계획 단계가 다른 도구로 우회할 수 있게 합니다.
"""
import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from app.agents.evidence import ToolCall


MAX_RESULTS = 8
MAX_TEXT = 1500


@dataclass
class ToolContext:
    """도구 실행에 필요한 외부 자원. 에이전트 실행마다 만들어 주입합니다(테스트에서는 가짜로 대체)."""

    connection: Any = None
    as_of: date | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def cutoff_date(self):
        subject = self.extra.get("subject", {})
        value = self.as_of or subject.get("published_date") or subject.get("accident_date")
        return date.fromisoformat(str(value)[:10]) if value else None


@dataclass(frozen=True)
class Tool:
    """name·description은 계획 모델에 그대로 보입니다. run(인자, 문맥)은 Evidence 목록을 돌려줍니다."""

    name: str
    description: str
    arguments: type[BaseModel]
    run: Callable[[BaseModel, ToolContext], list]


class ToolRequest(BaseModel):
    """계획 모델이 요청한 도구 호출. 구조화 출력 제약 때문에 인자는 JSON 문자열로 받습니다."""

    tool: str
    reason: str
    arguments_json: str


def clip(text, limit=MAX_TEXT):
    """근거 원문을 공백 정리 후 limit자로 자릅니다. 잘랐으면 끝에 '…'를 붙입니다."""

    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


class ToolBox:
    """에이전트가 쓸 수 있는 도구 묶음과 실행기입니다."""

    def __init__(self, tools, *, max_results=MAX_RESULTS):
        self.tools = {tool.name: tool for tool in tools}
        self.max_results = max_results

        if len(self.tools) != len(tools):
            raise ValueError("도구 이름이 중복되었습니다.")

    def describe(self):
        """계획 모델에 줄 도구 목록: 이름, 설명, 인자 JSON 스키마."""

        return [{"name": tool.name, "description": tool.description,
                 "arguments": tool.arguments.model_json_schema()} for tool in self.tools.values()]

    def call(self, request, context, step):
        """도구 하나를 실행합니다.

        입력: request(ToolRequest), context(ToolContext), step(계획 단계 번호)
        출력: (ToolCall, list[Evidence]). 알 수 없는 도구·잘못된 인자·실행 오류는 예외 대신 ToolCall.error로 남깁니다.
        """

        call = ToolCall(step=step, tool=request.tool, reason=request.reason)

        try:
            raw = json.loads(request.arguments_json or "{}")
        except json.JSONDecodeError:
            return call.model_copy(update={"error": "인자가 JSON 형식이 아닙니다."}), []

        call = call.model_copy(update={"arguments": raw if isinstance(raw, dict) else {"value": raw}})
        tool = self.tools.get(request.tool)

        if tool is None:
            return call.model_copy(update={"error": f"알 수 없는 도구입니다: {request.tool}"}), []

        try:
            arguments = tool.arguments.model_validate(raw)
        except ValidationError as exc:
            problems = "; ".join(f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in exc.errors())
            return call.model_copy(update={"error": f"인자 검증 실패: {problems}"}), []

        try:
            found = list(tool.run(arguments, context))[:self.max_results]
        except Exception as exc:  # noqa: BLE001 - 도구 하나의 실패로 조사 전체를 멈추지 않습니다.
            return call.model_copy(update={"error": f"{type(exc).__name__}: {clip(str(exc), 200)}"}), []

        return call, found
