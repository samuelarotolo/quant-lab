import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Project
from app.db.session import get_db
from app.deps import require_auth

router = APIRouter(prefix="/api/projects", tags=["projects"], dependencies=[Depends(require_auth)])


class ProjectCreate(BaseModel):
    name: str


class ProjectPatch(BaseModel):
    name: str | None = None
    settings: dict | None = None


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "project"


def to_dict(p: Project) -> dict:
    return {
        "id": str(p.id),
        "name": p.name,
        "slug": p.slug,
        "settings": p.settings,
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
    }


@router.get("")
async def list_projects(db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = (await db.execute(select(Project).order_by(Project.created_at.desc()))).scalars().all()
    return [to_dict(p) for p in rows]


@router.post("", status_code=201)
async def create_project(body: ProjectCreate, db: AsyncSession = Depends(get_db)) -> dict:
    base = slugify(body.name)
    slug = base
    n = 1
    while (await db.execute(select(Project).where(Project.slug == slug))).scalar_one_or_none():
        n += 1
        slug = f"{base}-{n}"
    project = Project(name=body.name, slug=slug)
    db.add(project)
    await db.commit()
    return to_dict(project)


async def get_project_or_404(db: AsyncSession, project_id: uuid.UUID) -> Project:
    project = (
        await db.execute(select(Project).where(Project.id == project_id))
    ).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    return project


@router.get("/{project_id}")
async def get_project(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> dict:
    return to_dict(await get_project_or_404(db, project_id))


@router.patch("/{project_id}")
async def patch_project(
    project_id: uuid.UUID, body: ProjectPatch, db: AsyncSession = Depends(get_db)
) -> dict:
    project = await get_project_or_404(db, project_id)
    if body.name is not None:
        project.name = body.name
    if body.settings is not None:
        project.settings = {**project.settings, **body.settings}
    await db.commit()
    return to_dict(project)


@router.delete("/{project_id}", status_code=204)
async def delete_project(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> None:
    project = await get_project_or_404(db, project_id)
    await db.delete(project)
    await db.commit()
