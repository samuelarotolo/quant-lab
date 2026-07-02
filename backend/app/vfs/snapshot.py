"""Snapshots: git-like commits over the VFS. A snapshot is a {path: blob_sha}
manifest; restore writes new versions (history is never rewound)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Snapshot
from app.vfs import store


async def create_snapshot(
    db: AsyncSession, project_id, trigger: str, label: str | None = None
) -> Snapshot:
    tree = await store.get_tree(db, project_id)
    manifest = {f.path: f.blob_sha for f in tree}
    snapshot = Snapshot(project_id=project_id, trigger=trigger, label=label, manifest=manifest)
    db.add(snapshot)
    await db.flush()
    return snapshot


async def restore_snapshot(db: AsyncSession, project_id, snapshot_id) -> list[str]:
    """Bring HEAD to the snapshot's state. Returns changed paths."""
    snapshot = (
        await db.execute(
            select(Snapshot).where(Snapshot.id == snapshot_id, Snapshot.project_id == project_id)
        )
    ).scalar_one_or_none()
    if snapshot is None:
        raise store.NotFound(str(snapshot_id))

    manifest: dict[str, str] = snapshot.manifest
    head_files = {f.path: f for f in await store.get_tree(db, project_id)}
    changed: list[str] = []

    # Paths in the snapshot that differ from (or are missing at) HEAD.
    for path, sha in manifest.items():
        current = head_files.get(path)
        if current is None or current.blob_sha != sha:
            content = await store.get_blob(sha)
            await store.write_file(db, project_id, path, content, created_by="user")
            changed.append(path)

    # Paths at HEAD that the snapshot doesn't contain → tombstone.
    for path in head_files:
        if path not in manifest:
            await store.delete_file(db, project_id, path, created_by="user")
            changed.append(path)

    return changed
