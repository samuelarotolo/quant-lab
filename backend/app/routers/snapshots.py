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


async def _get_snapshot(db: AsyncSession, project_id: uuid.UUID, snapshot_id: uuid.UUID) -> Snapshot:
    snap = (
        await db.execute(
            select(Snapshot).where(Snapshot.id == snapshot_id, Snapshot.project_id == project_id)
        )
    ).scalar_one_or_none()
    if snap is None:
        raise HTTPException(status_code=404, detail="snapshot not found")
    return snap


@router.get("/{snapshot_id}/diff")
async def diff_snapshot(
    project_id: uuid.UUID,
    snapshot_id: uuid.UUID,
    against: str = "head",
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Changes from the snapshot to `against` (HEAD or another snapshot id).
    status is relative to that direction: added = exists only in target,
    removed = exists only in the snapshot, modified = different content."""
    snap = await _get_snapshot(db, project_id, snapshot_id)
    base: dict[str, str] = snap.manifest

    if against == "head":
        target = {f.path: f.blob_sha for f in await store.get_tree(db, project_id)}
    else:
        try:
            other_id = uuid.UUID(against)
        except ValueError:
            raise HTTPException(
                status_code=400, detail="against must be 'head' or a snapshot id"
            ) from None
        target = (await _get_snapshot(db, project_id, other_id)).manifest

    entries = []
    for path in sorted(set(base) | set(target)):
        in_base, in_target = path in base, path in target
        if in_base and not in_target:
            entries.append({"path": path, "status": "removed"})
        elif in_target and not in_base:
            entries.append({"path": path, "status": "added"})
        elif base[path] != target[path]:
            entries.append({"path": path, "status": "modified"})
    return {
        "snapshot": to_dict(snap),
        "against": against,
        "entries": entries,
    }


@router.get("/{snapshot_id}/file")
async def snapshot_file(
    project_id: uuid.UUID,
    snapshot_id: uuid.UUID,
    path: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Content of one file as captured by the snapshot (for diff views)."""
    snap = await _get_snapshot(db, project_id, snapshot_id)
    sha = snap.manifest.get(path)
    if sha is None:
        raise HTTPException(status_code=404, detail="path not in snapshot")
    content = await store.get_blob(sha)
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return {"path": path, "binary": True, "size_bytes": len(content), "content": None}
    return {"path": path, "binary": False, "size_bytes": len(content), "content": text}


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
