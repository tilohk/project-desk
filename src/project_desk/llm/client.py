"""A narrow interface for structured-output calls, with the Anthropic implementation.

Features depend on ``LLMClient``, not on the SDK, so tests use a fake and the evals can swap
models. The real client uses structured outputs (JSON schema) and server-side refusal fallbacks.
"""

import json
import time
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import anthropic
from anthropic.types.beta import BetaOutputConfigParam, BetaUserMessageParam

FALLBACK_BETA = "server-side-fallback-2026-07-01"


@dataclass(frozen=True)
class LLMRequest:
    model: str
    system: str
    user: str
    schema: dict[str, Any]
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    max_tokens: int = 4000


@dataclass(frozen=True)
class LLMResponse:
    #: Parsed JSON output, or ``None`` when there is none (refusal, truncation, error).
    data: dict[str, Any] | None
    text: str
    #: The model that produced the answer (differs from the request after a fallback).
    model: str
    stop_reason: str | None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    latency_ms: int = 0
    request_id: str | None = None
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class LLMClient(Protocol):
    def complete(self, request: LLMRequest) -> LLMResponse: ...


class AnthropicClient:
    """Calls the Messages API. Credentials resolve as in the SDK: an explicit key, else
    ``ANTHROPIC_API_KEY``, else a profile from ``ant auth login``."""

    def __init__(self, api_key: str | None = None, *, timeout: float = 120.0) -> None:
        self._client = (
            anthropic.Anthropic(api_key=api_key, timeout=timeout)
            if api_key
            else anthropic.Anthropic(timeout=timeout)
        )

    def complete(self, request: LLMRequest) -> LLMResponse:
        output_config: BetaOutputConfigParam = {
            "effort": request.effort,
            "format": {"type": "json_schema", "schema": request.schema},
        }
        user_message: BetaUserMessageParam = {"role": "user", "content": request.user}
        started = time.monotonic()
        try:
            message = self._client.beta.messages.create(
                model=request.model,
                max_tokens=request.max_tokens,
                system=request.system,
                messages=[user_message],
                output_config=output_config,
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.APIError as api_error:
            return LLMResponse(
                data=None,
                text="",
                model=request.model,
                stop_reason=None,
                latency_ms=_elapsed(started),
                error=f"{type(api_error).__name__}: {api_error}",
            )

        text = "".join(block.text for block in message.content if block.type == "text")
        data: dict[str, Any] | None = None
        error: str | None = None
        if message.stop_reason not in ("refusal", "max_tokens"):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                error = f"invalid JSON: {exc}"
            else:
                if isinstance(parsed, dict):
                    data = parsed
                else:
                    error = "JSON output is not an object"
        usage = message.usage
        return LLMResponse(
            data=data,
            text=text,
            model=message.model,
            stop_reason=message.stop_reason,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            cache_write_tokens=usage.cache_creation_input_tokens or 0,
            latency_ms=_elapsed(started),
            request_id=message._request_id,  # public despite the underscore (SDK docs)
            error=error,
        )


def _elapsed(started: float) -> int:
    return round((time.monotonic() - started) * 1000)
