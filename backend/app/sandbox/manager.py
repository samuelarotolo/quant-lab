"""Docker container lifecycle for sandbox runs.

Everything here is SYNCHRONOUS (docker-py) — callers must run these functions
via anyio.to_thread / run_coroutine_threadsafe bridges. Never call from the
event loop directly."""

import threading
from collections.abc import Callable

import docker

from app.config import settings

_client: docker.DockerClient | None = None
_client_lock = threading.Lock()
_running: dict[str, str] = {}  # run_id -> container id


def get_client() -> docker.DockerClient:
    global _client
    with _client_lock:
        if _client is None:
            _client = docker.from_env()
    return _client


def docker_ping() -> None:
    get_client().ping()


def cancel(run_id: str) -> None:
    """Kill a running sandbox. Removing it from the map first makes
    run_container report status 'killed' rather than 'failed'."""
    cid = _running.pop(run_id, None)
    if cid is None:
        return
    try:
        get_client().containers.get(cid).kill()
    except Exception:  # noqa: BLE001 — already gone is fine
        pass


def run_container(
    run_id: str,
    argv: list[str],
    project_id: str,
    env: dict[str, str],
    timeout_s: int,
    on_output: Callable[[str, str], None],
) -> tuple[int, str]:
    """Run argv in a locked-down sandbox container, streaming output.

    Returns (exit_code, status) with status in succeeded|failed|timeout|killed.
    on_output(stream, chunk) is called from THIS thread — it must be threadsafe.
    """
    client = get_client()
    container = client.containers.create(
        image=settings.sandbox_image,
        command=argv,
        user="1000:1000",
        network=settings.sandbox_network,
        working_dir=f"{settings.sandbox_workspace_root}/{project_id}/tree",
        environment=env,
        volumes={
            settings.workspaces_volume: {"bind": settings.sandbox_workspace_root, "mode": "rw"}
        },
        mem_limit=settings.sandbox_mem_limit,
        memswap_limit=settings.sandbox_mem_limit,
        nano_cpus=settings.sandbox_nano_cpus,
        pids_limit=settings.sandbox_pids_limit,
        cap_drop=["ALL"],
        security_opt=["no-new-privileges:true"],
        read_only=True,
        tmpfs={"/tmp": "size=512m"},
        detach=True,
    )
    _running[run_id] = container.id

    finished = threading.Event()
    timed_out = threading.Event()

    def _watchdog() -> None:
        if not finished.wait(timeout_s):
            timed_out.set()
            try:
                container.kill()
            except Exception:  # noqa: BLE001
                pass

    watchdog = threading.Thread(target=_watchdog, daemon=True)

    exit_code = -1
    cancelled = False
    try:
        container.start()
        watchdog.start()
        for stdout_chunk, stderr_chunk in container.attach(stream=True, logs=True, demux=True):
            if stdout_chunk:
                on_output("stdout", stdout_chunk.decode("utf-8", errors="replace"))
            if stderr_chunk:
                on_output("stderr", stderr_chunk.decode("utf-8", errors="replace"))
        result = container.wait(timeout=15)
        exit_code = int(result.get("StatusCode", -1))
    finally:
        finished.set()
        cancelled = _running.pop(run_id, None) is None  # cancel() removed it
        try:
            container.remove(force=True)
        except Exception:  # noqa: BLE001
            pass

    if timed_out.is_set():
        return exit_code, "timeout"
    if cancelled:
        return exit_code, "killed"
    return exit_code, "succeeded" if exit_code == 0 else "failed"
