"""Materialize a project's VFS into the shared workspaces volume for sandbox
runs, and re-ingest changes afterwards.

Layout inside the volume (mounted at settings.workspaces_root in the backend):
    {workspaces_root}/{project_id}/tree/...        ← the working tree
    {workspaces_root}/{project_id}/.manifest.json  ← last-sync index

Index shape: {"src/x.py": {"sha": "<sha256>", "mtime": 1719874000.0, "size": 123}}
"""

import fnmatch
import hashlib
import json
import shutil
from pathlib import Path

import anyio
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.vfs import store


def project_root(project_id) -> Path:
    return Path(settings.workspaces_root) / str(project_id)


def tree_dir(project_id) -> Path:
    return project_root(project_id) / "tree"


def _index_path(project_id) -> Path:
    return project_root(project_id) / ".manifest.json"


def _load_index(project_id) -> dict:
    try:
        return json.loads(_index_path(project_id).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_index(project_id, index: dict) -> None:
    _index_path(project_id).parent.mkdir(parents=True, exist_ok=True)
    _index_path(project_id).write_text(json.dumps(index))


SANDBOX_UID = 1000  # the sandbox container user; the tree must be writable by it


def _chown_tree(root: Path) -> None:
    """Backend runs as root; hand the working tree to the sandbox user."""
    import os

    for p in [root, *root.rglob("*")]:
        try:
            os.chown(p, SANDBOX_UID, SANDBOX_UID)
        except OSError:
            pass


def _is_denied(path: str) -> bool:
    parts = path.split("/")
    for deny in settings.reingest_denylist:
        if any(fnmatch.fnmatch(part, deny) for part in parts):
            return True
    return path.endswith(".pyc")


async def materialize(db: AsyncSession, project_id) -> None:
    """Sync the working tree to match the DB HEAD, touching only changed paths."""
    head = {f.path: f.blob_sha for f in await store.get_tree(db, project_id)}
    index = _load_index(project_id)
    root = tree_dir(project_id)

    def _apply(writes: dict[str, bytes], deletes: list[str]) -> dict:
        root.mkdir(parents=True, exist_ok=True)
        for path, content in writes.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            st = target.stat()
            index[path] = {"sha": head[path], "mtime": st.st_mtime, "size": st.st_size}
        for path in deletes:
            (root / path).unlink(missing_ok=True)
            index.pop(path, None)
        _chown_tree(root)
        _save_index(project_id, index)
        return index

    writes: dict[str, bytes] = {}
    for path, sha in head.items():
        if index.get(path, {}).get("sha") != sha:
            writes[path] = await store.get_blob(sha)
    deletes = [p for p in index if p not in head]

    await anyio.to_thread.run_sync(_apply, writes, deletes)


async def reingest(db: AsyncSession, project_id) -> list[str]:
    """Ingest working-tree changes back into the VFS after a sandbox run.
    Returns the list of changed VFS paths."""
    index = _load_index(project_id)
    root = tree_dir(project_id)

    def _scan() -> tuple[dict[str, bytes], list[str]]:
        """Returns (changed {path: content}, deleted paths)."""
        changed: dict[str, bytes] = {}
        seen: set[str] = set()
        if not root.exists():
            return {}, []
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(root).as_posix()
            if _is_denied(rel):
                continue
            st = p.stat()
            if st.st_size > settings.reingest_max_file_bytes:
                continue
            seen.add(rel)
            idx = index.get(rel)
            # mtime can be coarse under VirtioFS — verify by hash when unsure.
            if idx is not None and idx["size"] == st.st_size and idx["mtime"] == st.st_mtime:
                continue
            content = p.read_bytes()
            if idx is not None and hashlib.sha256(content).hexdigest() == idx["sha"]:
                index[rel] = {"sha": idx["sha"], "mtime": st.st_mtime, "size": st.st_size}
                continue
            changed[rel] = content
        deleted = [p for p in index if p not in seen and not _is_denied(p)]
        return changed, deleted

    changed, deleted = await anyio.to_thread.run_sync(_scan)

    touched: list[str] = []
    for path, content in changed.items():
        head = await store.write_file(db, project_id, path, content, created_by="sandbox")
        st = (root / path).stat()
        index[path] = {"sha": head.blob_sha, "mtime": st.st_mtime, "size": st.st_size}
        touched.append(path)
    for path in deleted:
        try:
            await store.delete_file(db, project_id, path, created_by="sandbox")
            touched.append(path)
        except store.NotFound:
            pass
        index.pop(path, None)

    if touched:
        await anyio.to_thread.run_sync(_save_index, project_id, index)
    return touched


async def wipe_workspace(project_id) -> None:
    def _rm() -> None:
        shutil.rmtree(project_root(project_id), ignore_errors=True)

    await anyio.to_thread.run_sync(_rm)
