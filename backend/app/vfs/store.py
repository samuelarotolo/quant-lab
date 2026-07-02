"""Content-addressed virtual file system.

Blob bodies live in MinIO at blobs/{sha[:2]}/{sha}; metadata, HEAD state, and
full version history live in Postgres. Everything below HEAD is append-only.
"""

import hashlib
import mimetypes
import posixpath

import anyio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import s3
from app.db.models import Blob, File, FileVersion


class VfsError(Exception):
    pass


class InvalidPath(VfsError):
    pass


class NotFound(VfsError):
    pass


class Conflict(VfsError):
    def __init__(self, current_version: int, current_content: bytes | None):
        self.current_version = current_version
        self.current_content = current_content
        super().__init__(f"version conflict: current={current_version}")


def normalize_path(path: str) -> str:
    path = posixpath.normpath(path.strip().lstrip("/"))
    if not path or path == "." or path.startswith("../") or path == ".." or "\x00" in path:
        raise InvalidPath(f"invalid path: {path!r}")
    return path


def blob_key(sha: str) -> str:
    return f"blobs/{sha[:2]}/{sha}"


async def put_blob(db: AsyncSession, content: bytes) -> str:
    sha = hashlib.sha256(content).hexdigest()
    existing = (await db.execute(select(Blob).where(Blob.sha256 == sha))).scalar_one_or_none()
    if existing is None:
        await anyio.to_thread.run_sync(s3.put_bytes, blob_key(sha), content)
        db.add(Blob(sha256=sha, size_bytes=len(content), s3_key=blob_key(sha)))
        await db.flush()
    return sha


async def get_blob(sha: str) -> bytes:
    return await anyio.to_thread.run_sync(s3.get_bytes, blob_key(sha))


async def get_head(db: AsyncSession, project_id, path: str) -> File | None:
    return (
        await db.execute(
            select(File).where(File.project_id == project_id, File.path == path)
        )
    ).scalar_one_or_none()


async def get_tree(db: AsyncSession, project_id) -> list[File]:
    rows = (
        await db.execute(
            select(File)
            .where(File.project_id == project_id, File.is_deleted.is_(False))
            .order_by(File.path)
        )
    ).scalars().all()
    return list(rows)


async def read_file(db: AsyncSession, project_id, path: str) -> tuple[File, bytes]:
    path = normalize_path(path)
    head = await get_head(db, project_id, path)
    if head is None or head.is_deleted:
        raise NotFound(path)
    return head, await get_blob(head.blob_sha)


async def write_file(
    db: AsyncSession,
    project_id,
    path: str,
    content: bytes,
    created_by: str,
    expected_version: int | None = None,
) -> File:
    """Write a new version. If expected_version is given and doesn't match HEAD,
    raises Conflict with the current state (optimistic concurrency)."""
    path = normalize_path(path)
    head = await get_head(db, project_id, path)

    if expected_version is not None:
        current = 0 if head is None or head.is_deleted else head.version
        if current != expected_version:
            current_content = None
            if head is not None and not head.is_deleted:
                current_content = await get_blob(head.blob_sha)
            raise Conflict(current, current_content)

    sha = await put_blob(db, content)
    next_version = 1 if head is None else head.version + 1
    mime = mimetypes.guess_type(path)[0]

    db.add(
        FileVersion(
            project_id=project_id,
            path=path,
            version=next_version,
            blob_sha=sha,
            created_by=created_by,
        )
    )
    if head is None:
        head = File(
            project_id=project_id,
            path=path,
            blob_sha=sha,
            size_bytes=len(content),
            mime=mime,
            version=next_version,
            updated_by=created_by,
        )
        db.add(head)
    else:
        head.blob_sha = sha
        head.size_bytes = len(content)
        head.mime = mime
        head.version = next_version
        head.updated_by = created_by
        head.is_deleted = False
    await db.flush()
    return head


async def delete_file(
    db: AsyncSession,
    project_id,
    path: str,
    created_by: str,
    expected_version: int | None = None,
) -> None:
    path = normalize_path(path)
    head = await get_head(db, project_id, path)
    if head is None or head.is_deleted:
        raise NotFound(path)
    if expected_version is not None and head.version != expected_version:
        raise Conflict(head.version, await get_blob(head.blob_sha))

    next_version = head.version + 1
    db.add(
        FileVersion(
            project_id=project_id,
            path=path,
            version=next_version,
            blob_sha=None,
            created_by=created_by,
            deleted=True,
        )
    )
    head.version = next_version
    head.updated_by = created_by
    head.is_deleted = True
    await db.flush()


async def list_versions(db: AsyncSession, project_id, path: str) -> list[FileVersion]:
    path = normalize_path(path)
    rows = (
        await db.execute(
            select(FileVersion)
            .where(FileVersion.project_id == project_id, FileVersion.path == path)
            .order_by(FileVersion.version.desc())
        )
    ).scalars().all()
    return list(rows)
