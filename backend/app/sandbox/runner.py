"""Run orchestration: snapshot → materialize → execute in sandbox → re-ingest.

`execute()` is awaitable and returns a result summary — the agent's run tools
await it directly; the manual-executions router wraps it in a task and follows
along on the run's event channel."""

import asyncio
import secrets
import shlex
import uuid
from functools import partial

import anyio
from sqlalchemy import select

from app.config import settings
from app.db.models import ExecutionRun, utcnow
from app.db.session import SessionLocal
from app.events.bus import bus
from app.sandbox import manager
from app.vfs import materialize, snapshot, store

_semaphore = asyncio.Semaphore(settings.max_concurrent_sandboxes)

OUTPUT_CAP = 2 * 1024 * 1024  # keep at most 2MB per stream in memory/blobs
TAIL_CHARS = 20_000  # what the agent tool sees inline
# Async-side hard deadline on top of the container's wall-clock timeout. The
# docker attach stream has no read timeout and can miss EOF on fast-exiting
# containers (docker-py quirk) — without this guard the whole turn hangs
# forever on a stuck thread.
ORCHESTRATION_GRACE_S = 60


def _argv(kind: str, command: str) -> list[str]:
    if kind == "python":
        return ["python", "-u", *shlex.split(command)]
    return ["/bin/sh", "-c", command]


async def execute(
    project_id: uuid.UUID,
    kind: str,
    command: str,
    session_id: uuid.UUID | None = None,
    tool_call_id: str | None = None,
    timeout_s: int | None = None,
    run_id: uuid.UUID | None = None,
) -> dict:
    """Run `command` in the project sandbox. Returns a JSON-safe summary."""
    timeout_s = timeout_s or settings.sandbox_default_timeout_s
    run_token = secrets.token_urlsafe(32)

    async with SessionLocal() as db:
        snap_before = await snapshot.create_snapshot(db, project_id, trigger="pre_execution")
        run = ExecutionRun(
            id=run_id or uuid.uuid4(),
            project_id=project_id,
            session_id=session_id,
            kind=kind,
            command=command,
            run_token=run_token,
            snapshot_before_id=snap_before.id,
            limits={"timeout_s": timeout_s, "mem": settings.sandbox_mem_limit},
        )
        db.add(run)
        await db.commit()
        rid = run.id

    channel = f"session:{session_id}" if session_id else f"run:{rid}"
    persist_sid = session_id

    async def emit(type_: str, payload: dict) -> None:
        await bus.publish(channel, type_, payload, session_id=persist_sid)

    stdout_parts: list[str] = []
    stderr_parts: list[str] = []
    loop = asyncio.get_running_loop()

    def on_output(stream: str, chunk: str) -> None:
        """Called from the docker thread — bridge into the loop."""
        parts = stdout_parts if stream == "stdout" else stderr_parts
        if sum(len(p) for p in parts) < OUTPUT_CAP:
            parts.append(chunk)
        if session_id and tool_call_id:
            payload = {"tool_call_id": tool_call_id, "chunk": chunk, "stream": stream}
            coro = emit("tool_call.output.delta", payload)
        else:
            coro = emit("run.output.delta", {"stream": stream, "chunk": chunk})
        asyncio.run_coroutine_threadsafe(coro, loop)

    async with _semaphore:
        async with SessionLocal() as db:
            await materialize.materialize(db, project_id)
            run = (
                await db.execute(select(ExecutionRun).where(ExecutionRun.id == rid))
            ).scalar_one()
            run.status = "running"
            run.started_at = utcnow()
            await db.commit()

        env = {
            "QUANTLAB_API_URL": settings.internal_api_url,
            "QUANTLAB_RUN_TOKEN": run_token,
            "MPLBACKEND": "Agg",
            "MPLCONFIGDIR": "/tmp",
            "HOME": "/tmp",
        }
        try:
            # abandon_on_cancel: if this task is cancelled (or the deadline
            # fires), do NOT wait for the docker thread — it may be stuck on
            # a dead attach socket. The thread is abandoned; manager.cancel
            # kills the container so it usually unblocks and exits anyway.
            async with asyncio.timeout(timeout_s + ORCHESTRATION_GRACE_S):
                exit_code, status = await anyio.to_thread.run_sync(
                    partial(
                        manager.run_container,
                        str(rid),
                        _argv(kind, command),
                        str(project_id),
                        env,
                        timeout_s,
                        on_output,
                    ),
                    abandon_on_cancel=True,
                )
        except TimeoutError:
            await anyio.to_thread.run_sync(manager.cancel, str(rid))
            stderr_parts.append(
                "\n[sandbox orchestration timed out — container reaped, output may be incomplete]\n"
            )
            exit_code, status = -1, "timeout"

    stdout = "".join(stdout_parts)
    stderr = "".join(stderr_parts)

    async with SessionLocal() as db:
        changed_paths = await materialize.reingest(db, project_id)
        snap_after_id = None
        if changed_paths:
            snap_after = await snapshot.create_snapshot(db, project_id, trigger="post_execution")
            snap_after_id = snap_after.id

        run = (await db.execute(select(ExecutionRun).where(ExecutionRun.id == rid))).scalar_one()
        run.status = status
        run.exit_code = exit_code
        run.snapshot_after_id = snap_after_id
        if stdout:
            run.stdout_blob_sha = await store.put_blob(db, stdout.encode())
        if stderr:
            run.stderr_blob_sha = await store.put_blob(db, stderr.encode())
        run.finished_at = utcnow()
        await db.commit()

    if changed_paths:
        await emit("files.changed", {"paths": changed_paths})
    await emit(
        "run.completed",
        {
            "run_id": str(rid),
            "exit_code": exit_code,
            "status": status,
            "changed_paths": changed_paths,
        },
    )

    return {
        "run_id": str(rid),
        "status": status,
        "exit_code": exit_code,
        "stdout_tail": stdout[-TAIL_CHARS:],
        "stderr_tail": stderr[-TAIL_CHARS:],
        "changed_paths": changed_paths,
        "timed_out": status == "timeout",
    }
