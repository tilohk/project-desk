"""Watches the root folders and passes changed Live Sets to the importer.

Ableton writes a set in several steps, so events for a path are debounced: the import runs once
the path has been quiet for ``debounce_seconds``. All imports run on one worker thread, so the
database only ever has one writer from this side.
"""

import logging
import queue
import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path

from watchdog.events import (
    DirDeletedEvent,
    DirModifiedEvent,
    FileSystemEvent,
    FileSystemEventHandler,
)
from watchdog.observers import Observer

from project_desk.importer import Importer, ImportStatus

logger = logging.getLogger(__name__)


class _JobKind(Enum):
    SCAN = auto()
    CHANGED = auto()
    REMOVED = auto()


@dataclass(frozen=True)
class _Job:
    kind: _JobKind
    path: Path | None = None


class Debouncer:
    """Calls ``callback(key)`` once a key has had no new events for ``delay`` seconds."""

    def __init__(self, delay: float, callback: Callable[[Path], None]) -> None:
        self._delay = delay
        self._callback = callback
        self._timers: dict[Path, threading.Timer] = {}
        self._lock = threading.Lock()

    def touch(self, key: Path) -> None:
        with self._lock:
            existing = self._timers.pop(key, None)
            if existing is not None:
                existing.cancel()
            timer = threading.Timer(self._delay, self._fire, args=(key,))
            timer.daemon = True
            self._timers[key] = timer
            timer.start()

    def _fire(self, key: Path) -> None:
        with self._lock:
            self._timers.pop(key, None)
        self._callback(key)

    def cancel_all(self) -> None:
        with self._lock:
            for timer in self._timers.values():
                timer.cancel()
            self._timers.clear()


class _Handler(FileSystemEventHandler):
    def __init__(self, watcher: "SetWatcher") -> None:
        self._watcher = watcher

    def on_any_event(self, event: FileSystemEvent) -> None:
        if isinstance(event, DirModifiedEvent | DirDeletedEvent):
            return
        source = Path(str(event.src_path))
        if event.event_type == "moved":
            self._watcher.notify(source)
            self._watcher.notify(Path(str(event.dest_path)))
        elif event.event_type in {"created", "modified", "deleted", "closed"}:
            self._watcher.notify(source)


class SetWatcher:
    def __init__(
        self,
        importer: Importer,
        roots: list[Path],
        *,
        debounce_seconds: float = 2.0,
        on_processed: Callable[[Path | None], None] | None = None,
    ) -> None:
        self._importer = importer
        self._roots = [root for root in roots if root.is_dir()]
        self._jobs: queue.Queue[_Job | None] = queue.Queue()
        self._debouncer = Debouncer(debounce_seconds, self._enqueue)
        self._observer = Observer()
        self._worker = threading.Thread(target=self._work, name="set-importer", daemon=True)
        self._on_processed = on_processed

    def start(self, *, initial_scan: bool = True) -> None:
        self._worker.start()
        if initial_scan:
            self._jobs.put(_Job(_JobKind.SCAN))
        handler = _Handler(self)
        for root in self._roots:
            self._observer.schedule(handler, str(root), recursive=True)
        self._observer.start()
        logger.info("watching %d folder(s)", len(self._roots))

    def stop(self) -> None:
        self._observer.stop()
        self._observer.join(timeout=5)
        self._debouncer.cancel_all()
        self._jobs.put(None)
        self._worker.join(timeout=30)

    def notify(self, path: Path) -> None:
        if path.suffix == ".als" and not path.name.startswith("."):
            self._debouncer.touch(path)

    def _enqueue(self, path: Path) -> None:
        kind = _JobKind.CHANGED if path.exists() else _JobKind.REMOVED
        self._jobs.put(_Job(kind, path))

    def _work(self) -> None:
        while (job := self._jobs.get()) is not None:
            try:
                self._run(job)
            except Exception:
                # One bad file or a database hiccup must not stop the watcher.
                logger.exception("import failed: %s", job.path.name if job.path else "scan")
            finally:
                if self._on_processed is not None:
                    self._on_processed(job.path)

    def _run(self, job: _Job) -> None:
        if job.kind is _JobKind.SCAN:
            summary = self._importer.scan()
            logger.info(
                "scan finished: %d sets, %d new, %d failed, %d missing",
                len(summary.results),
                summary.count(ImportStatus.CREATED),
                summary.count(ImportStatus.FAILED),
                summary.marked_missing,
            )
        elif job.path is not None and job.kind is _JobKind.REMOVED:
            self._importer.handle_removal(job.path)
        elif job.path is not None:
            self._importer.handle_change(job.path)
