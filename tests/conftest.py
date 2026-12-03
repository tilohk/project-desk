import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from project_desk.app import create_app
from project_desk.config import Settings
from project_desk.db.session import create_db_engine, make_session_factory, migrate


@pytest.fixture(autouse=True)
def _isolate_from_local_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never read the developer's .env and never call a real model."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name in list(os.environ):
        if name.startswith("PROJECT_DESK_"):
            monkeypatch.delenv(name)

    def no_network(*_args: object) -> object:
        msg = "a test tried to call a real model; use tests/fake_llm.py"
        raise AssertionError(msg)

    monkeypatch.setattr("project_desk.llm.client.OllamaClient.complete", no_network)


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    """A fresh SQLite database file, created through the real migrations."""
    engine = create_db_engine(f"sqlite:///{tmp_path / 'test.db'}")
    migrate(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return make_session_factory(engine)


@pytest.fixture
def session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    with session_factory() as session:
        yield session


@pytest.fixture
def music_root(tmp_path: Path) -> Path:
    folder = tmp_path / "music"
    folder.mkdir()
    return folder


@pytest.fixture
def app_settings(tmp_path: Path, music_root: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        roots=[music_root],
        inbox=tmp_path / "inbox",
        watch=False,
        port=8765,
    )


@pytest.fixture
def client(app_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(app_settings), base_url="http://127.0.0.1:8765") as client:
        yield client
