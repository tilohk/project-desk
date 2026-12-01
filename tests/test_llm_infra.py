"""The Ollama client against a small fake Ollama server on localhost, and run logging."""

import json
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from sqlalchemy.orm import Session

from project_desk.db.models import LLMRunStatus
from project_desk.llm.client import LLMRequest, OllamaClient, require_loopback_url
from project_desk.llm.runs import record_run, runs_today, start_of_local_day
from tests.fake_llm import answer

REAL_COMPLETE = OllamaClient.complete
REQUEST = LLMRequest(model="qwen3:8b", system="s", user="u", schema={"type": "object"})


class FakeOllama:
    """Records requests and replies with a scripted status and body."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.status = 200
        self.body: Any = {}

    def handler(self) -> type[BaseHTTPRequestHandler]:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers["Content-Length"])
                fake.requests.append(
                    {"path": self.path, "body": json.loads(self.rfile.read(length))}
                )
                payload = (
                    fake.body if isinstance(fake.body, bytes) else json.dumps(fake.body).encode()
                )
                self.send_response(fake.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_args: object) -> None:
                pass

        return Handler


@pytest.fixture
def ollama(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[FakeOllama, OllamaClient]]:
    monkeypatch.setattr(OllamaClient, "complete", REAL_COMPLETE)  # conftest blocks it
    fake = FakeOllama()
    server = HTTPServer(("127.0.0.1", 0), fake.handler())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield fake, OllamaClient(f"http://127.0.0.1:{server.server_port}", timeout=5)
    finally:
        server.shutdown()
        server.server_close()


def reply(content: str, done_reason: str = "stop") -> dict[str, Any]:
    return {
        "model": "qwen3:8b",
        "message": {"role": "assistant", "content": content},
        "done": True,
        "done_reason": done_reason,
        "prompt_eval_count": 812,
        "eval_count": 95,
    }


def test_client_sends_schema_and_local_options(ollama: tuple[FakeOllama, OllamaClient]) -> None:
    fake, client = ollama
    fake.body = reply('{"ok": true}')

    response = client.complete(REQUEST)

    assert response.data == {"ok": True}
    assert (response.input_tokens, response.output_tokens) == (812, 95)
    assert response.stop_reason == "end"
    assert response.error is None
    sent = fake.requests[0]
    assert sent["path"] == "/api/chat"
    body = sent["body"]
    assert body["format"] == {"type": "object"}
    assert body["stream"] is False
    assert body["think"] is False
    assert body["messages"] == [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "u"},
    ]
    assert body["options"] == {"temperature": 0, "num_ctx": 16384, "num_predict": 2048}


@pytest.mark.parametrize(
    ("content", "done_reason", "stop_reason", "error"),
    [
        ("not json", "stop", "end", "invalid JSON"),
        ("[1, 2]", "stop", "end", "JSON output is not an object"),
        ('{"cut', "length", "max_tokens", None),
    ],
)
def test_client_reports_unusable_output(
    ollama: tuple[FakeOllama, OllamaClient],
    content: str,
    done_reason: str,
    stop_reason: str,
    error: str | None,
) -> None:
    fake, client = ollama
    fake.body = reply(content, done_reason)

    response = client.complete(REQUEST)

    assert response.data is None
    assert response.stop_reason == stop_reason
    assert (response.error or "").startswith(error or "")
    assert (response.error is None) == (error is None)


def test_client_reports_server_errors(ollama: tuple[FakeOllama, OllamaClient]) -> None:
    fake, client = ollama
    fake.status, fake.body = 404, {"error": "model 'qwen3:8b' not found"}

    response = client.complete(REQUEST)

    assert response.stop_reason is None
    assert response.error == 'HTTP 404: {"error": "model \'qwen3:8b\' not found"}'


def test_client_reports_garbage_responses(ollama: tuple[FakeOllama, OllamaClient]) -> None:
    fake, client = ollama
    fake.body = b"<html>not ollama</html>"

    response = client.complete(REQUEST)

    assert (response.error or "").startswith("invalid response from Ollama")


def test_client_reports_an_unreachable_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(OllamaClient, "complete", REAL_COMPLETE)
    with socket_closed_port() as port:
        response = OllamaClient(f"http://127.0.0.1:{port}", timeout=2).complete(REQUEST)

    assert response.stop_reason is None
    assert (response.error or "").startswith("Ollama not reachable")


def socket_closed_port() -> Any:
    import contextlib
    import socket

    @contextlib.contextmanager
    def closed() -> Iterator[int]:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        yield port

    return closed()


@pytest.mark.parametrize("url", ["http://10.0.0.5:11434", "http://ollama.example.com"])
def test_client_refuses_remote_servers(url: str) -> None:
    with pytest.raises(ValueError, match="must run on this machine"):
        OllamaClient(url)
    with pytest.raises(ValueError, match="must run on this machine"):
        require_loopback_url(url)


# Run logging


def test_runs_are_recorded_and_counted(session: Session) -> None:
    run = record_run(
        session,
        feature="change_summary",
        prompt_version="v1",
        request=REQUEST,
        response=answer({"x": 1}, input_tokens=2000, output_tokens=500),
        status=LLMRunStatus.OK,
        check_failures=[],
    )
    record_run(
        session,
        feature="change_summary",
        prompt_version="v1",
        request=REQUEST,
        response=answer(None),
        status=LLMRunStatus.FAILED_CHECK,
        check_failures=["changes not covered: ['c2']"],
    )

    assert (run.model, run.input_tokens, run.output_tokens, run.latency_ms) == (
        "qwen3:8b",
        2000,
        500,
        1234,
    )
    assert len(run.input_hash) == 64
    assert runs_today(session) == {LLMRunStatus.OK: 1, LLMRunStatus.FAILED_CHECK: 1}


def test_day_starts_at_local_midnight() -> None:
    now = datetime(2026, 12, 1, 15, 30, tzinfo=UTC)

    start = start_of_local_day(now)

    assert start.astimezone().hour == 0
    assert start <= now
