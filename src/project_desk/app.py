"""FastAPI application factory."""

from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from project_desk import __version__


class Health(BaseModel):
    """Response of the health endpoint."""

    status: Literal["ok"]
    version: str


def create_app() -> FastAPI:
    """Build the API application."""
    app = FastAPI(
        title="Project desk",
        version=__version__,
        # Interactive docs are useful locally; the API is never reachable from outside.
        docs_url="/docs",
        redoc_url=None,
    )

    @app.get("/health")
    def health() -> Health:
        return Health(status="ok", version=__version__)

    return app
