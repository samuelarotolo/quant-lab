import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.deps import require_auth
from app.vfs import store

router = APIRouter(
    prefix="/api/projects/{project_id}/files", tags=["files"], dependencies=[Depends(require_auth)]
)

TEXT_LIMIT = 5 * 1024 * 1024


class FileWrite(BaseModel):
    content: str


def _decode(content: bytes) -> str | None:
    if len(content) > TEXT_LIMIT:
        return None
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return None


@router.get("/tree")
async def get_tree(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> dict:
    tree = await store.get_tree(db, project_id)
    return {
        "tree": [
            {
                "path": f.path,
                "size_bytes": f.size_bytes,
                "mime": f.mime,
                "version": f.version,
                "updated_by": f.updated_by,
                "updated_at": f.updated_at.isoformat(),
            }
            for f in tree
        ]
    }


@router.get("")
async def read_file(
    project_id: uuid.UUID, path: str = Query(...), db: AsyncSession = Depends(get_db)
) -> dict:
    try:
        head, content = await store.read_file(db, project_id, path)
    except store.NotFound:
        raise HTTPException(status_code=404, detail="file not found") from None
    except store.InvalidPath as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    text = _decode(content)
    return {
        "path": head.path,
        "content": text,
        "binary": text is None,
        "version": head.version,
        "mime": head.mime,
        "size_bytes": head.size_bytes,
    }


@router.put("")
async def write_file(
    project_id: uuid.UUID,
    body: FileWrite,
    path: str = Query(...),
    if_match: str | None = Header(default=None, alias="If-Match"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    expected = int(if_match) if if_match is not None else None
    try:
        head = await store.write_file(
            db,
            project_id,
            path,
            body.content.encode("utf-8"),
            created_by="user",
            expected_version=expected,
        )
    except store.Conflict as conflict:
        raise HTTPException(
            status_code=409,
            detail={
                "current_version": conflict.current_version,
                "current_content": (
                    conflict.current_content.decode("utf-8", errors="replace")
                    if conflict.current_content is not None
                    else None
                ),
            },
        ) from None
    except store.InvalidPath as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    await db.commit()
    return {"path": head.path, "version": head.version}


@router.delete("")
async def delete_file(
    project_id: uuid.UUID,
    path: str = Query(...),
    if_match: str | None = Header(default=None, alias="If-Match"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    expected = int(if_match) if if_match is not None else None
    try:
        await store.delete_file(db, project_id, path, created_by="user", expected_version=expected)
    except store.NotFound:
        raise HTTPException(status_code=404, detail="file not found") from None
    except store.Conflict as conflict:
        raise HTTPException(
            status_code=409, detail={"current_version": conflict.current_version}
        ) from None
    await db.commit()
    return {"ok": True}


@router.get("/versions")
async def list_versions(
    project_id: uuid.UUID, path: str = Query(...), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    versions = await store.list_versions(db, project_id, path)
    return [
        {
            "version": v.version,
            "created_by": v.created_by,
            "created_at": v.created_at.isoformat(),
            "deleted": v.deleted,
        }
        for v in versions
    ]
