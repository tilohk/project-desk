"""A narrow interface for structured-output calls, implemented with a local Ollama server.

Features depend on ``LLMClient``, not on a provider, so tests use a fake and the eval can run
any model. The app is local-only (docs/adr/0007): the Ollama URL must be a loopback address.
"""

import ipaddress
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

#: Large enough for the biggest diff the summaries accept (10 changes, long device lists) plus
#: the prompt and answer. Smaller is faster and leaves RAM for the DAW.
CONTEXT_TOKENS = 8192
#: Keep the model in memory this long after the last call, then free the RAM.
KEEP_ALIVE = "5m"


@dataclass(frozen=True)
class LLMRequest:
    model: str
    system: str
    user: str
    schema: dict[str, Any]
    max_tokens: int = 2048
    #: Let reasoning models think before answering (slower; off by default).
    thinking: bool = False


@dataclass(frozen=True)
class LLMResponse:
    #: Parsed JSON output, or ``None`` when there is none (truncation, error, invalid JSON).
    data: dict[str, Any] | None
    text: str
    model: str
    #: ``"end"`` for a complete answer, ``"max_tokens"`` when cut off.
    stop_reason: str | None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    error: str | None = None


class LLMClient(Protocol):
    def complete(self, request: LLMRequest) -> LLMResponse: ...


def require_loopback_url(url: str) -> str:
    """Reject any LLM endpoint that is not on this machine."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        msg = f"not an http(s) URL: {url!r}"
        raise ValueError(msg)
    host = parts.hostname
    if host != "localhost":
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = False
        if not loopback:
            msg = f"the LLM must run on this machine (loopback address), got {host!r}"
            raise ValueError(msg)
    return url.rstrip("/")


class OllamaClient:
    """Calls Ollama's ``/api/chat`` with a JSON schema as the output format."""

    def __init__(self, base_url: str = "http://127.0.0.1:11434", *, timeout: float = 300.0) -> None:
        self._url = require_loopback_url(base_url) + "/api/chat"
        self._timeout = timeout

    def complete(self, request: LLMRequest) -> LLMResponse:
        body = {
            "model": request.model,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "format": request.schema,
            "stream": False,
            "think": request.thinking,
            "keep_alive": KEEP_ALIVE,
            "options": {
                "temperature": 0,
                "num_ctx": CONTEXT_TOKENS,
                "num_predict": request.max_tokens,
            },
        }
        http_request = urllib.request.Request(  # noqa: S310 (URL checked to be loopback http)
            self._url,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        started = time.monotonic()
        try:
            with urllib.request.urlopen(http_request, timeout=self._timeout) as response:  # noqa: S310
                payload = json.loads(response.read())
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")[:300]
            return self._failed(request, started, f"HTTP {error.code}: {detail}")
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            reason = getattr(error, "reason", error)
            return self._failed(request, started, f"Ollama not reachable: {reason}")
        except json.JSONDecodeError as error:
            return self._failed(request, started, f"invalid response from Ollama: {error}")

        text = str(payload.get("message", {}).get("content", ""))
        stop_reason = "max_tokens" if payload.get("done_reason") == "length" else "end"
        data: dict[str, Any] | None = None
        error_text: str | None = None
        if stop_reason == "end":
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                error_text = f"invalid JSON: {exc}"
            else:
                if isinstance(parsed, dict):
                    data = parsed
                else:
                    error_text = "JSON output is not an object"
        return LLMResponse(
            data=data,
            text=text,
            model=str(payload.get("model", request.model)),
            stop_reason=stop_reason,
            input_tokens=int(payload.get("prompt_eval_count", 0)),
            output_tokens=int(payload.get("eval_count", 0)),
            latency_ms=_elapsed(started),
            error=error_text,
        )

    @staticmethod
    def _failed(request: LLMRequest, started: float, error: str) -> LLMResponse:
        return LLMResponse(
            data=None,
            text="",
            model=request.model,
            stop_reason=None,
            latency_ms=_elapsed(started),
            error=error,
        )


def _elapsed(started: float) -> int:
    return round((time.monotonic() - started) * 1000)
