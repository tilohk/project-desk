import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from project_desk import __version__
from project_desk.app import create_app
from project_desk.config import Settings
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
