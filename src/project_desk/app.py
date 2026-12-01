"""FastAPI application factory."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from project_desk import __version__
from project_desk.api import changes, notes, projects, releases, tags
from project_desk.api.security import LocalRequestGuard, allowed_origins_for
from project_desk.changes.service import LLMSettings, SummaryWorker
from project_desk.config import Settings
from project_desk.db.session import create_db_engine, make_session_factory, migrate
from project_desk.importer import Importer
from project_desk.llm.client import AnthropicClient, LLMClient
from project_desk.watcher import SetWatcher

logger = logging.getLogger(__name__)

#: The Vite dev server, which proxies API calls during UI development.
DEV_UI_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")
#: The built web UI (``npm run build`` in ``ui/``). Not in git; served when present.
WEB_DIR = Path(__file__).parent / "web"


class Health(BaseModel):
    """Response of the health endpoint."""

    status: Literal["ok"]
    version: str


def create_app(
    settings: Settings | None = None,
    *,
    web_dir: Path = WEB_DIR,
    llm_client: LLMClient | None = None,
) -> FastAPI:
    """Build the API application, plus the web UI when it has been built.

    ``llm_client`` replaces the Anthropic client (tests); it is only used when LLM summaries
    are enabled in the settings.
    """
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        engine = create_db_engine(settings.database_url)
        migrate(engine)
        session_factory = make_session_factory(engine)
        llm = _llm_settings(settings, llm_client)
        worker = None
        if llm.client is not None:
            worker = SummaryWorker(session_factory, llm)
            worker.start()
        importer = Importer(
            session_factory,
            settings.roots,
            on_new_save=None if worker is None else worker.submit,
        )
        app.state.session_factory = session_factory
        app.state.importer = importer
        app.state.llm = llm
        watcher = None
        if settings.watch and settings.roots:
            watcher = SetWatcher(importer, settings.roots)
            watcher.start()
        try:
            yield
        finally:
            if watcher is not None:
                watcher.stop()
            if worker is not None:
                worker.stop()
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
    for module in (projects, notes, tags, releases, changes):
        api.include_router(module.router)
    app.include_router(api)

    if (web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
    else:
        logger.info("web UI not built; run 'npm run build' in ui/ to serve it")

    return app


def _llm_settings(settings: Settings, override: LLMClient | None) -> LLMSettings:
    client: LLMClient | None = None
    if settings.llm_enabled:
        key = settings.anthropic_api_key
        client = override or AnthropicClient(None if key is None else key.get_secret_value())
        logger.info(
            "LLM summaries on (%s, budget $%.2f/day)",
            settings.llm_model,
            settings.llm_daily_budget_usd,
        )
    return LLMSettings(
        client=client,
        model=settings.llm_model,
        effort=settings.llm_effort,
        daily_budget_usd=settings.llm_daily_budget_usd,
    )
