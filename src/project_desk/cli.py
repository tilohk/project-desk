"""Command line entry point: ``project-desk`` starts the local API server."""

import uvicorn

from project_desk.app import create_app
from project_desk.config import Settings


def main() -> None:
    """Start the API server on the configured loopback address."""
    settings = Settings()
    uvicorn.run(
        create_app(),
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
    )
