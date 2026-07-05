from contextlib import asynccontextmanager

import anyio
from fastapi import FastAPI
from sqlalchemy import select, text, update

from app import s3
from app.agent import loop
from app.db.models import AgentSession, Analysis, ExecutionRun
from app.db.session import SessionLocal, engine
from app.routers import (
    agent,
    auth,
    copilot,
    data,
    executions,
    files,
    internal_data,
    projects,
    snapshots,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await anyio.to_thread.run_sync(s3.ensure_bucket)
    # Crash recovery: anything left 'running' by a previous process is dead.
    async with SessionLocal() as db:
        await db.execute(
            update(ExecutionRun)
            .where(ExecutionRun.status.in_(["queued", "running"]))
            .values(status="failed")
        )
        await db.execute(
            update(Analysis)
            .where(Analysis.status.in_(["queued", "running"]))
            .values(status="failed", error="backend restarted while the analysis was running")
        )
        stuck_sessions = (
            await db.execute(select(AgentSession.id).where(AgentSession.status == "running"))
        ).scalars().all()
        await db.commit()
    # Emit terminal events (not just a status flip) so pages that were mid-turn
    # unblock as soon as their SSE stream reconnects and replays.
    for session_id in stuck_sessions:
        await loop.recover_stuck_session(
            session_id,
            reason="the backend restarted while this turn was running — partial work is saved",
        )
    yield
    await engine.dispose()


app = FastAPI(
    title="quant-lab",
    lifespan=lifespan,
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
)

app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(files.router)
app.include_router(snapshots.router)
app.include_router(agent.router)
app.include_router(executions.router)
app.include_router(data.router)
app.include_router(copilot.router)
app.include_router(internal_data.router)


@app.get("/api/health")
async def health() -> dict:
    checks: dict[str, str] = {}
    try:
        async with SessionLocal() as db:
            await db.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["postgres"] = f"error: {exc}"

    try:
        await anyio.to_thread.run_sync(s3.ensure_bucket)
        checks["minio"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["minio"] = f"error: {exc}"

    try:
        from app.sandbox.manager import docker_ping

        await anyio.to_thread.run_sync(docker_ping)
        checks["docker"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["docker"] = f"error: {exc}"

    status = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": status, "checks": checks}
