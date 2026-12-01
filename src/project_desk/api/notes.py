"""Notes for future work on a project."""

from fastapi import APIRouter, Response
from sqlalchemy import select

from project_desk.api import queries
from project_desk.api.deps import SessionDep, not_found
from project_desk.api.schemas import NoteCreate, NoteOut, NoteUpdate
from project_desk.db.models import Note, Project, ProjectVersion

router = APIRouter(tags=["notes"])


@router.get("/projects/{project_id}/notes")
def list_notes(project_id: int, session: SessionDep) -> list[NoteOut]:
    if session.get(Project, project_id) is None:
        raise not_found("project")
    notes = session.scalars(
        select(Note).where(Note.project_id == project_id).order_by(Note.created_at.desc())
    )
    return [NoteOut.model_validate(note) for note in notes]


@router.post("/projects/{project_id}/notes", status_code=201)
def create_note(project_id: int, body: NoteCreate, session: SessionDep) -> NoteOut:
    if session.get(Project, project_id) is None:
        raise not_found("project")
    version_id = body.version_id
    if version_id is None:
        latest = queries.latest_version(session, project_id)
        version_id = None if latest is None else latest.id
    else:
        version = session.get(ProjectVersion, version_id)
        if version is None or version.project_id != project_id:
            raise not_found("version")
    note = Note(project_id=project_id, text=body.text, version_id=version_id)
    session.add(note)
    session.flush()
    return NoteOut.model_validate(note)


@router.patch("/notes/{note_id}")
def update_note(note_id: int, body: NoteUpdate, session: SessionDep) -> NoteOut:
    note = session.get(Note, note_id)
    if note is None:
        raise not_found("note")
    if body.text is not None:
        note.text = body.text
    if body.done is not None:
        note.done = body.done
    session.flush()
    return NoteOut.model_validate(note)


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int, session: SessionDep) -> Response:
    note = session.get(Note, note_id)
    if note is None:
        raise not_found("note")
    session.delete(note)
    return Response(status_code=204)
