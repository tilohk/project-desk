"""Request dependencies."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session, sessionmaker

from project_desk.importer import Importer


def get_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session, session.begin():
        yield session


def get_importer(request: Request) -> Importer:
    importer: Importer = request.app.state.importer
    return importer


SessionDep = Annotated[Session, Depends(get_session)]
ImporterDep = Annotated[Importer, Depends(get_importer)]


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{what} not found")
