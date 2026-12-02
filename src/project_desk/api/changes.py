"""Changes between versions."""

from fastapi import APIRouter, Request
from pydantic import BaseModel

from project_desk.api.deps import not_found
from project_desk.changes.diff import FactValue
from project_desk.changes.service import get_changes

router = APIRouter(tags=["changes"])


class ChangeOut(BaseModel):
    id: str
    kind: str
    track: str | None
    facts: dict[str, FactValue]


class ChangesOut(BaseModel):
    version_id: int
    previous_version_id: int | None
    changes: list[ChangeOut]
    #: Grouped sentences written in code (one per kind of change).
    template: list[str]


@router.get("/versions/{version_id}/changes")
def version_changes(version_id: int, request: Request) -> ChangesOut:
    view = get_changes(request.app.state.session_factory, version_id)
    if view is None:
        raise not_found("version")
    return ChangesOut(
        version_id=view.version_id,
        previous_version_id=view.previous_version_id,
        changes=[ChangeOut.model_validate(c.model_dump()) for c in view.changes],
        template=view.template,
    )
