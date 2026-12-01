"""Tags (genre, mood, custom)."""

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select

from project_desk.api.deps import SessionDep, not_found
from project_desk.api.schemas import TagCreate, TagOut
from project_desk.db.models import Tag

router = APIRouter(tags=["tags"])


@router.get("/tags")
def list_tags(session: SessionDep) -> list[TagOut]:
    tags = session.scalars(select(Tag).order_by(Tag.category, Tag.name))
    return [TagOut.model_validate(tag) for tag in tags]


@router.post("/tags", status_code=201)
def create_tag(body: TagCreate, session: SessionDep) -> TagOut:
    existing = session.scalars(
        select(Tag).where(Tag.category == body.category, Tag.name == body.name)
    ).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="tag already exists")
    tag = Tag(name=body.name, category=body.category)
    session.add(tag)
    session.flush()
    return TagOut.model_validate(tag)


@router.delete("/tags/{tag_id}", status_code=204)
def delete_tag(tag_id: int, session: SessionDep) -> Response:
    tag = session.get(Tag, tag_id)
    if tag is None:
        raise not_found("tag")
    session.delete(tag)
    return Response(status_code=204)
