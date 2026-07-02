import asyncio
import uuid

import anyio
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ExecutionRun
from app.db.session import get_db
from app.deps import require_auth
from app.events.bus import bus, sse_format
from app.sandbox import manager, runner

router = APIRouter(tags=["executions"], dependencies=[Depends(require_auth)])


class ExecutionCreate(BaseModel):
    command: str
    kind: str = "python"
    timeout_s: int | None = None


@router.post("/api/projects/{project_id}/executions", status_code=202)
async def create_execution(project_id: uuid.UUID, body: ExecutionCreate) -> dict:
    if body.kind not in ("python", "shell"):
        raise HTTPException(status_code=400, detail="kind must be python or shell")
    run_id = uuid.uuid4()
    asyncio.create_task(
        runner.execute(
            project_id=project_id,
            kind=body.kind,
            command=body.command,
            timeout_s=body.timeout_s,
            run_id=run_id,
        )
    )
    return {"id": str(run_id)}


@router.get("/api/executions/{run_id}")
async def get_execution(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> dict:
    run = (
        await db.execute(select(ExecutionRun).where(ExecutionRun.id == run_id))
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return {
        "id": str(run.id),
        "project_id": str(run.project_id),
        "kind": run.kind,
        "command": run.command,
        "status": run.status,
        "exit_code": run.exit_code,
        "created_at": run.created_at.isoformat(),
    }


@router.get("/api/executions/{run_id}/events")
async def execution_events(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    run = (
        await db.execute(select(ExecutionRun).where(ExecutionRun.id == run_id))
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")

    channel = f"run:{run_id}"
    q = bus.subscribe(channel)

    async def stream():
        try:
            # If the run already finished before the client attached, tell it.
            if run.status in ("succeeded", "failed", "timeout", "killed"):
                yield sse_format(
                    {
                        "seq": 1,
                        "type": "run.completed",
                        "payload": {
                            "run_id": str(run_id),
                            "exit_code": run.exit_code,
                            "status": run.status,
                            "changed_paths": [],
                        },
                    }
                )
                return
            while True:
                event = await q.get()
                yield sse_format(event)
                if event["type"] == "run.completed":
                    return
        finally:
            bus.unsubscribe(channel, q)

    return StreamingResponse(stream(), media_type="text/event-stream")


@router.post("/api/executions/{run_id}/cancel")
async def cancel_execution(run_id: uuid.UUID) -> dict:
    await anyio.to_thread.run_sync(manager.cancel, str(run_id))
    return {"ok": True}
