import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from project_desk import __version__
from project_desk.app import create_app
from project_desk.config import Settings
from project_desk.llm.client import AnthropicClient, LLMRequest
from tests import als_builder as b


def test_health_reports_ok_and_version(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


@pytest.mark.usefixtures("client")
def test_startup_creates_a_private_data_dir(app_settings: Settings) -> None:
    assert (app_settings.data_dir / "project-desk.db").is_file()
    assert app_settings.data_dir.stat().st_mode & 0o777 == 0o700


def test_startup_with_watch_scans_the_roots(tmp_path: Path, music_root: Path) -> None:
    (music_root / "song.als").write_bytes(b.compress(b.live_set()))
    settings = Settings(data_dir=tmp_path / "data", roots=[music_root], watch=True)

    with TestClient(create_app(settings), base_url="http://127.0.0.1:8765") as client:
        for _ in range(200):
            if client.get("/api/projects").json():
                break
            time.sleep(0.02)
        assert [p["name"] for p in client.get("/api/projects").json()] == ["song"]


def test_built_ui_is_served_with_security_headers(app_settings: Settings, tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>Project desk</title>")

    app = create_app(app_settings, web_dir=web)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        page = client.get("/")
        api = client.get("/api/projects")
        docs = client.get("/docs")

    assert page.status_code == 200
    assert "Project desk" in page.text
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff"
    assert api.json() == []
    assert "content-security-policy" not in docs.headers


def test_without_a_built_ui_only_the_api_is_served(app_settings: Settings, tmp_path: Path) -> None:
    with TestClient(
        create_app(app_settings, web_dir=tmp_path / "missing"), base_url="http://127.0.0.1:8765"
    ) as client:
        assert client.get("/").status_code == 404
        assert client.get("/health").status_code == 200


def test_tests_cannot_reach_the_real_api() -> None:
    with pytest.raises(AssertionError, match="real Anthropic API"):
        AnthropicClient(api_key="not-a-real-key").complete(
            LLMRequest(model="m", system="s", user="u", schema={})
        )
