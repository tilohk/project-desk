from pathlib import Path

import pytest
from pydantic import ValidationError

from project_desk.config import Settings


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep a developer's real .env and environment out of these tests."""
    monkeypatch.chdir(tmp_path)
    for name in ("PROJECT_DESK_HOST", "PROJECT_DESK_PORT", "PROJECT_DESK_LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)


def test_defaults_bind_to_loopback() -> None:
    settings = Settings()

    assert settings.host == "127.0.0.1"
    assert settings.port == 8765


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "::1", "localhost"])
def test_loopback_hosts_are_accepted(host: str) -> None:
    assert Settings(host=host).host == host


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.20", "::", "example.com", ""])  # noqa: S104
def test_non_loopback_hosts_are_rejected(host: str) -> None:
    with pytest.raises(ValidationError, match="host must be"):
        Settings(host=host)


def test_settings_are_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_DESK_PORT", "9000")
    monkeypatch.setenv("PROJECT_DESK_LOG_LEVEL", "debug")

    settings = Settings()

    assert settings.port == 9000
    assert settings.log_level == "debug"


@pytest.mark.parametrize("port", ["80", "70000"])
def test_out_of_range_ports_are_rejected(monkeypatch: pytest.MonkeyPatch, port: str) -> None:
    monkeypatch.setenv("PROJECT_DESK_PORT", port)

    with pytest.raises(ValidationError):
        Settings()


def test_roots_are_expanded_and_must_be_absolute(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_DESK_ROOTS", '["~/Music", "/Volumes/Studio"]')

    settings = Settings()

    assert settings.roots == [Path.home() / "Music", Path("/Volumes/Studio")]

    with pytest.raises(ValidationError, match="must be absolute"):
        Settings(roots=[Path("relative/folder")])


def test_database_lives_in_the_data_dir(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)

    assert settings.database_url == f"sqlite:///{tmp_path / 'project-desk.db'}"


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:11434", "http://localhost:11434/", "http://[::1]:11434"]
)
def test_local_ollama_urls_are_accepted(url: str) -> None:
    assert Settings(ollama_url=url).ollama_url == url.rstrip("/")


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("http://192.168.1.10:11434", "must run on this machine"),
        ("https://api.example.com", "must run on this machine"),
        ("ftp://127.0.0.1", "not an http"),
        ("127.0.0.1:11434", "not an http"),
    ],
)
def test_remote_llm_urls_are_rejected(url: str, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Settings(ollama_url=url)
