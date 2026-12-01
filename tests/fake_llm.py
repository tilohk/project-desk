"""A scripted stand-in for the LLM client: no network, no cost."""

from collections.abc import Callable
from typing import Any

from project_desk.llm.client import LLMRequest, LLMResponse

Responder = Callable[[LLMRequest], LLMResponse]


def answer(
    data: dict[str, Any] | None,
    *,
    model: str = "claude-opus-5-5",
    stop_reason: str = "end_turn",
    error: str | None = None,
    input_tokens: int = 1000,
    output_tokens: int = 200,
) -> LLMResponse:
    return LLMResponse(
        data=data,
        text="" if data is None else str(data),
        model=model,
        stop_reason=stop_reason,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=1234,
        request_id="req_test",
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


def covering_answer(request: LLMRequest, headline: str = "Several changes") -> LLMResponse:
    """A valid summary that references every change in the request, one point per change."""
    import json
    import re

    changes = json.loads(re.search(r"<changes>(.*)</changes>", request.user, re.S).group(1))  # type: ignore[union-attr]
    ids = [c["id"] for c in changes]
    return answer(
        {
            "headline": {"text": headline, "change_ids": ids[:1]},
            "points": [{"text": "One structural change.", "change_ids": [cid]} for cid in ids][:6]
            if len(ids) <= 6
            else [{"text": "Several tracks changed.", "change_ids": ids}],
        }
    )
