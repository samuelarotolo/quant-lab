"""Execution tools: run code in the project's sandboxed container.

The sandbox has numpy/pandas/scipy/matplotlib/statsmodels/sklearn/vectorbt/ta
preinstalled plus `import quantlab as ql` for market data. No internet access."""

import json

from app.agent.registry import Tool, ToolContext, register, schema
from app.sandbox import runner

MAX_TIMEOUT_S = 1800


def _summary(result: dict) -> str:
    out = {
        "status": result["status"],
        "exit_code": result["exit_code"],
        "stdout": result["stdout_tail"],
        "stderr": result["stderr_tail"],
        "files_changed": result["changed_paths"],
    }
    if result["timed_out"]:
        out["note"] = "run hit the wall-clock timeout and was killed"
    return json.dumps(out)


def _timeout(inp: dict) -> int | None:
    t = inp.get("timeout_s")
    if t is None:
        return None
    return max(1, min(int(t), MAX_TIMEOUT_S))


async def _run_python(ctx: ToolContext, inp: dict) -> str:
    result = await runner.execute(
        project_id=ctx.project_id,
        kind="python",
        command=inp["target"],
        session_id=ctx.session_id,
        tool_call_id=ctx.tool_call_id,
        timeout_s=_timeout(inp),
    )
    return _summary(result)


async def _run_shell(ctx: ToolContext, inp: dict) -> str:
    result = await runner.execute(
        project_id=ctx.project_id,
        kind="shell",
        command=inp["command"],
        session_id=ctx.session_id,
        tool_call_id=ctx.tool_call_id,
        timeout_s=_timeout(inp),
    )
    return _summary(result)


register(
    Tool(
        name="run_python",
        description=(
            "Run a Python script from the workspace in the sandbox (e.g. 'backtest.py' or "
            "'backtest.py --fast'). Write the script with write_file first. stdout/stderr "
            "stream back; files the script writes are saved to the workspace automatically. "
            "Use `import quantlab as ql` inside scripts for market data (ql.ohlcv, ql.fred, "
            "ql.edgar_filings). Default timeout 300s."
        ),
        input_schema=schema(
            {
                "target": {
                    "type": "string",
                    "description": "script path plus optional args, e.g. 'backtest.py --years 5'",
                },
                "timeout_s": {
                    "type": ["integer", "null"],
                    "description": "wall-clock limit in seconds (default 300, max 1800)",
                },
            },
            ["target"],
        ),
        handler=_run_python,
    )
)
register(
    Tool(
        name="run_shell",
        description=(
            "Run a shell command in the sandbox (ls, cat, etc.). The sandbox has no internet "
            "access — pip install of new packages will fail; use preinstalled libraries. "
            "For Python scripts prefer run_python."
        ),
        input_schema=schema(
            {
                "command": {"type": "string"},
                "timeout_s": {"type": ["integer", "null"]},
            },
            ["command"],
        ),
        handler=_run_shell,
    )
)
