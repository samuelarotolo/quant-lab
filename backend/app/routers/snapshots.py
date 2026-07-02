import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Snapshot
from app.db.session import get_db
from app.deps import require_auth
from app.vfs import snapshot as snapshot_svc
from app.vfs import store

router = APIRouter(
    prefix="/api/projects/{project_id}/snapshots",
    tags=["snapshots"],
    dependencies=[Depends(require_auth)],
)


class SnapshotCreate(BaseModel):
    label: str | None = None


def to_dict(s: Snapshot) -> dict:
    return {
        "id": str(s.id),
        "label": s.label,
        "trigger": s.trigger,
        "file_count": len(s.manifest),
        "created_at": s.created_at.isoformat(),
    }


@router.get("")
async def list_snapshots(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = (
        await db.execute(
            select(Snapshot)
            .where(Snapshot.project_id == project_id)
            .order_by(Snapshot.created_at.desc())
            .limit(200)
        )
    ).scalars().all()
    return [to_dict(s) for s in rows]


@router.post("", status_code=201)
async def create_snapshot(
    project_id: uuid.UUID, body: SnapshotCreate, db: AsyncSession = Depends(get_db)
) -> dict:
    snap = await snapshot_svc.create_snapshot(db, project_id, trigger="manual", label=body.label)
    await db.commit()
    return to_dict(snap)


@router.post("/{snapshot_id}/restore")
async def restore_snapshot(
    project_id: uuid.UUID, snapshot_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> dict:
    try:
        changed = await snapshot_svc.restore_snapshot(db, project_id, snapshot_id)
    except store.NotFound:
        raise HTTPException(status_code=404, detail="snapshot not found") from None
    await db.commit()
    return {"restored": True, "changed_paths": changed}
