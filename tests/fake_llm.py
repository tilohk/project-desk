"""A scripted stand-in for the LLM client: no network, no cost."""

import json
from collections.abc import Callable
from typing import Any

from project_desk.llm.client import LLMRequest, LLMResponse

Responder = Callable[[LLMRequest], LLMResponse]


def answer(
    data: dict[str, Any] | None,
    *,
    model: str = "qwen3:8b",
    stop_reason: str | None = "end",
    error: str | None = None,
    input_tokens: int = 1000,
    output_tokens: int = 200,
) -> LLMResponse:
    return LLMResponse(
        data=data,
        text="" if data is None else json.dumps(data),
        model=model,
        stop_reason=stop_reason,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=1234,
        error=error,
    )


class FakeLLM:
    def __init__(self, responder: Responder | LLMResponse) -> None:
        self._responder = responder
        self.requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if isinstance(self._responder, LLMResponse):
            return self._responder
        return self._responder(request)
