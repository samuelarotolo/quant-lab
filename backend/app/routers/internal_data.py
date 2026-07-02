"""Sandbox-facing data endpoints, authenticated by execution-run bearer tokens."""

from io import BytesIO

import anyio.to_thread
import pyarrow as pa
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data import service
from app.data.providers.base import ProviderUnavailable
from app.data.schemas import FetchRequest
from app.db.models import ExecutionRun
from app.db.session import get_db

_ARROW_STREAM_MEDIA_TYPE = "application/vnd.apache.arrow.stream"


async def require_run_token(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Authorize a sandbox by the bearer token of its currently running execution."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    run = (
        await db.execute(
            select(ExecutionRun).where(
                ExecutionRun.run_token == token, ExecutionRun.status == "running"
            )
        )
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=401, detail="invalid or expired run token")


router = APIRouter(
    prefix="/internal/data", tags=["internal"], dependencies=[Depends(require_run_token)]
)


def _to_ipc_bytes(table: pa.Table) -> bytes:
    sink = BytesIO()
    with pa.ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)
    return sink.getvalue()


@router.post("/query")
async def query(req: FetchRequest, db: AsyncSession = Depends(get_db)) -> Response:
    try:
        table = await service.fetch(db, req)
    except ProviderUnavailable as exc:
        return JSONResponse(
            status_code=402,
            content={
                "error": "provider_unavailable",
                "provider": exc.provider,
                "reason": exc.reason,
                "alternatives": exc.alternatives,
                "hint": exc.hint,
            },
        )
    body = await anyio.to_thread.run_sync(_to_ipc_bytes, table)
    return Response(content=body, media_type=_ARROW_STREAM_MEDIA_TYPE)


@router.get("/providers")
async def list_providers() -> list[dict]:
    return await service.provider_status()
