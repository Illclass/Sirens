"""에이전트의 근거와 조사 기록입니다.

결론의 추적성을 위해 도구가 돌려준 원문은 모두 Evidence로 모으고, 어떤 도구를 왜 어떤 인자로 불렀는지는
ToolCall로 남깁니다. 작성 단계의 인용은 이 기록에 있는 근거 ID만 허용합니다.
"""
from typing import Any

from pydantic import BaseModel, Field


class Evidence(BaseModel):
    """도구가 찾은 근거 하나. evidence_id는 같은 원문이면 같은 값이어서 중복 수집을 막습니다."""

    evidence_id: str
    kind: str
    title: str
    text: str
    source_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ToolCall(BaseModel):
    """도구 호출 한 번의 기록. 실패해도 남겨서 무엇을 시도했는지 추적합니다."""

    step: int
    tool: str
    reason: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(default_factory=list)
    error: str | None = None


class Trace(BaseModel):
    """조사 기록: 호출 순서와 수집한 근거(근거 ID → 근거)."""

    calls: list[ToolCall] = Field(default_factory=list)
    evidence: dict[str, Evidence] = Field(default_factory=dict)

    def recorded(self, call, found):
        """호출과 새 근거를 더한 새 기록을 돌려줍니다. 이미 있는 근거는 다시 넣지 않습니다.

        입력: call(ToolCall), found(list[Evidence])
        출력: 새 Trace. call.evidence_ids에는 이번 호출이 찾은 근거 ID를(중복 포함) 순서대로 남깁니다.
        """

        evidence = dict(self.evidence)

        for item in found:
            evidence.setdefault(item.evidence_id, item)

        call = call.model_copy(update={"evidence_ids": [item.evidence_id for item in found]})
        return Trace(calls=[*self.calls, call], evidence=evidence)


class CitationError(ValueError):
    """작성 결과가 조사 기록에 없는 근거를 인용했습니다."""


def check_citations(trace, evidence_ids):
    """인용한 근거 ID가 모두 조사 기록에 있는지 검사합니다. 없으면 CitationError를 냅니다."""

    missing = [key for key in evidence_ids if key not in trace.evidence]

    if missing:
        raise CitationError(f"조사 기록에 없는 근거를 인용했습니다: {', '.join(missing)}")
