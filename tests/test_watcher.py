import threading
import time
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from project_desk.db.models import Project
from project_desk.importer import Importer, ImportResult
from project_desk.watcher import Debouncer, SetWatcher
from tests import als_builder as b

TIMEOUT = 10.0


def wait_for(condition: object, timeout: float = TIMEOUT) -> None:
    assert callable(condition)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.02)
    pytest.fail("condition not met in time")


def test_debouncer_fires_once_after_quiet_period() -> None:
    fired: list[Path] = []
    debouncer = Debouncer(0.1, fired.append)

    for _ in range(5):
        debouncer.touch(Path("a.als"))
        time.sleep(0.02)
    debouncer.touch(Path("b.als"))

    wait_for(lambda: len(fired) == 2)
    time.sleep(0.15)
    assert sorted(fired) == [Path("a.als"), Path("b.als")]


def test_debouncer_cancel_all_stops_pending_calls() -> None:
    fired: list[Path] = []
    debouncer = Debouncer(0.05, fired.append)
    debouncer.touch(Path("a.als"))

    debouncer.cancel_all()
    time.sleep(0.15)

    assert fired == []


def names(session_factory: sessionmaker[Session]) -> dict[str, bool]:
    with session_factory() as session:
        return {p.name: p.missing for p in session.scalars(select(Project))}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "music"
    folder.mkdir()
    return folder


def test_watcher_scans_then_follows_changes(
    session_factory: sessionmaker[Session], root: Path
) -> None:
    (root / "existing.als").write_bytes(b.compress(b.live_set()))
    processed = threading.Event()
    watcher = SetWatcher(
        Importer(session_factory, [root]),
        [root, root / "does-not-exist"],
        debounce_seconds=0.1,
        on_processed=lambda _path: processed.set(),
    )
    watcher.start()
    try:
        wait_for(lambda: names(session_factory) == {"existing": False})

        (root / "new.als").write_bytes(b.compress(b.live_set()))
        wait_for(lambda: names(session_factory).get("new") is False)

        (root / "existing.als").unlink()
        wait_for(lambda: names(session_factory).get("existing") is True)

        (root / "new.als").rename(root / "renamed.als")
        wait_for(lambda: names(session_factory).get("renamed") is False)
        wait_for(lambda: names(session_factory).get("new") is True)

        (root / "notes.txt").write_text("ignored")
        (root / ".hidden.als").write_bytes(b"ignored")
        assert processed.is_set()
    finally:
        watcher.stop()


def test_watcher_keeps_running_after_a_failing_import(
    session_factory: sessionmaker[Session], root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    importer = Importer(session_factory, [root])
    calls: list[Path] = []
    original = importer.handle_change

    def flaky(path: Path) -> ImportResult:
        calls.append(path)
        if len(calls) == 1:
            raise RuntimeError("database hiccup")
        return original(path)

    monkeypatch.setattr(importer, "handle_change", flaky)
    watcher = SetWatcher(importer, [root], debounce_seconds=0.05)
    watcher.start(initial_scan=False)
    try:
        (root / "first.als").write_bytes(b.compress(b.live_set()))
        wait_for(lambda: len(calls) >= 1)
        time.sleep(0.2)
        (root / "second.als").write_bytes(b.compress(b.live_set()))
        wait_for(lambda: names(session_factory).get("second") is False)
    finally:
        watcher.stop()
