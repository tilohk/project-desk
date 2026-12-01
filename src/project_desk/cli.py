"""Command line entry point: ``project-desk`` starts the local API server."""

import logging

import uvicorn

from project_desk.app import create_app
from project_desk.config import Settings


def main() -> None:
    """Start the API server on the configured loopback address."""
    settings = Settings()
    logging.basicConfig(
        level=settings.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
    )
