from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2 as httpx
import pytest
from sqlalchemy.orm import Session

from project_desk.db.models import LLMRunStatus
from project_desk.llm.client import FALLBACK_BETA, AnthropicClient, LLMRequest
from project_desk.llm.pricing import cost_usd
from project_desk.llm.runs import (
    budget_allows,
    record_run,
    runs_since,
    spent_today,
    start_of_local_day,
)
from tests.fake_llm import answer

REAL_COMPLETE = AnthropicClient.complete
REQUEST = LLMRequest(model="claude-opus-5-5", system="s", user="u", schema={"type": "object"})


def test_cost_uses_the_price_table() -> None:
    assert cost_usd("claude-opus-5-5", input_tokens=1_000_000, output_tokens=0) == 4.0
    assert cost_usd(
        "claude-haiku-5-5",
        input_tokens=1000,
        output_tokens=500,
        cache_read_tokens=2000,
        cache_write_tokens=1000,
    ) == pytest.approx(0.000495)
    assert cost_usd("unknown-model", input_tokens=1, output_tokens=1) is None


def test_runs_are_recorded_with_cost(session: Session) -> None:
    run = record_run(
        session,
        feature="change_summary",
        prompt_version="v1",
        request=REQUEST,
        response=answer({"x": 1}, input_tokens=2000, output_tokens=500),
        status=LLMRunStatus.OK,
        check_failures=[],
    )

    assert run.cost_usd == pytest.approx(0.018)
    assert run.served_model == "claude-opus-5-5"
    assert len(run.input_hash) == 64
    assert spent_today(session) == pytest.approx(0.018)
    assert [r.id for r in runs_since(session, days=1)] == [run.id]


def test_budget_blocks_unknown_models_and_overspending(session: Session) -> None:
    assert budget_allows(session, "claude-opus-5-5", 0.01) is True
    assert budget_allows(session, "typo-model", 100.0) is False

    record_run(
        session,
        feature="f",
        prompt_version="v1",
        request=REQUEST,
        response=answer(None, input_tokens=10_000, output_tokens=0),
        status=LLMRunStatus.ERROR,
        check_failures=[],
    )

    assert budget_allows(session, "claude-opus-5-5", 0.01) is False


def test_day_starts_at_local_midnight() -> None:
    now = datetime(2026, 12, 1, 15, 30, tzinfo=UTC)

    start = start_of_local_day(now)

    assert start.astimezone().hour == 0
    assert start <= now


# The Anthropic client wrapper, with the SDK call replaced


def fake_message(text: str, stop_reason: str = "end_turn") -> Any:
    message = SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=text),
        ],
        model="claude-opus-5-5",
        stop_reason=stop_reason,
        usage=SimpleNamespace(
            input_tokens=100,
            output_tokens=20,
            cache_read_input_tokens=None,
            cache_creation_input_tokens=5,
        ),
    )
    message._request_id = "req_1"
    return message


def patched_client(
    monkeypatch: pytest.MonkeyPatch, result: Any
) -> tuple[AnthropicClient, list[dict[str, Any]]]:
    # conftest blocks complete(); restore it here, the SDK call itself is replaced below.
    monkeypatch.setattr(AnthropicClient, "complete", REAL_COMPLETE)
    client = AnthropicClient(api_key="test-key-not-real")
    calls: list[dict[str, Any]] = []

    def create(**kwargs: Any) -> Any:
        calls.append(kwargs)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(client._client.beta.messages, "create", create)
    return client, calls


def test_client_sends_structured_output_with_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    client, calls = patched_client(monkeypatch, fake_message('{"ok": true}'))

    response = client.complete(REQUEST)

    assert response.data == {"ok": True}
    assert (response.input_tokens, response.cache_read_tokens, response.cache_write_tokens) == (
        100,
        0,
        5,
    )
    assert response.request_id == "req_1"
    sent = calls[0]
    assert sent["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": {"type": "object"}},
    }
    assert sent["fallbacks"] == "default"
    assert sent["betas"] == [FALLBACK_BETA]
    assert "temperature" not in sent


@pytest.mark.parametrize(
    ("text", "stop_reason", "error"),
    [
        ("not json", "end_turn", "invalid JSON"),
        ("[1, 2]", "end_turn", "JSON output is not an object"),
        ("", "refusal", None),
        ('{"cut', "max_tokens", None),
    ],
)
def test_client_reports_unusable_output(
    monkeypatch: pytest.MonkeyPatch, text: str, stop_reason: str, error: str | None
) -> None:
    client, _ = patched_client(monkeypatch, fake_message(text, stop_reason))

    response = client.complete(REQUEST)

    assert response.data is None
    assert response.stop_reason == stop_reason
    if error is None:
        assert response.error is None
    else:
        assert response.error is not None
        assert response.error.startswith(error)


def test_client_turns_api_errors_into_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    error = anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))
    client, _ = patched_client(monkeypatch, error)

    response = client.complete(REQUEST)

    assert response.data is None
    assert response.error is not None
    assert response.error.startswith("APIConnectionError")


def test_client_without_key_uses_sdk_credential_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "env-key-not-real")

    assert AnthropicClient()._client.api_key == "env-key-not-real"
