"""FastAPI application factory."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from project_desk import __version__
from project_desk.api import (
    changes,
    checks,
    notes,
    projects,
    recommendations,
    recordings,
    releases,
    report,
    suppressions,
    tags,
)
from project_desk.api.security import LocalRequestGuard, allowed_origins_for
from project_desk.config import Settings
from project_desk.db.session import create_db_engine, make_session_factory, migrate
from project_desk.importer import Importer
from project_desk.llm.client import OllamaClient
from project_desk.recordings import RecordingImporter
from project_desk.watcher import InboxWatcher, SetWatcher

logger = logging.getLogger(__name__)

#: The Vite dev server, which proxies API calls during UI development.
DEV_UI_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")
#: The built web UI (``npm run build`` in ``ui/``). Not in git; served when present.
WEB_DIR = Path(__file__).parent / "web"


class Health(BaseModel):
    """Response of the health endpoint."""

    status: Literal["ok"]
    version: str


def create_app(settings: Settings | None = None, *, web_dir: Path = WEB_DIR) -> FastAPI:
    """Build the API application, plus the web UI when it has been built."""
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        engine = create_db_engine(settings.database_url)
        migrate(engine)
        session_factory = make_session_factory(engine)
        importer = Importer(session_factory, settings.roots)
        app.state.session_factory = session_factory
        app.state.settings = settings
        app.state.llm_client = OllamaClient(settings.ollama_url)
        app.state.importer = importer
        recording_importer = RecordingImporter(
            session_factory, settings.inbox, timedelta(hours=settings.recording_match_hours)
        )
        app.state.recording_importer = recording_importer
        watchers: list[SetWatcher | InboxWatcher] = []
        if settings.watch and settings.roots:
            watchers.append(SetWatcher(importer, settings.roots))
        if settings.watch and recording_importer.inbox.is_dir():
            watchers.append(InboxWatcher(recording_importer))
        elif settings.watch:
            logger.info("no recording inbox at the configured path; takes are not watched")
        for watcher in watchers:
            watcher.start()
        try:
            yield
        finally:
            for watcher in watchers:
                watcher.stop()
            engine.dispose()

    app = FastAPI(
        title="Project desk",
        version=__version__,
        # Interactive docs are useful locally; the API is never reachable from outside.
        docs_url="/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        LocalRequestGuard,
        allowed_origins=allowed_origins_for(settings.port, DEV_UI_ORIGINS),
    )

    @app.get("/health")
    def health() -> Health:
        return Health(status="ok", version=__version__)

    api = APIRouter(prefix="/api")
    for module in (
        projects,
        notes,
        tags,
        releases,
        changes,
        checks,
        recordings,
        suppressions,
        report,
        recommendations,
    ):
        api.include_router(module.router)
    app.include_router(api)

    if (web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
    else:
        logger.info("web UI not built; run 'npm run build' in ui/ to serve it")

    return app
