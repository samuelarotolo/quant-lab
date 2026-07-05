"""The manual agentic loop: Anthropic Messages API with streaming, strict
tools, prompt caching, and SSE fan-out via the event bus.

Model params follow the current API surface for claude-opus-4-8: adaptive
thinking only (no budget_tokens), no sampling params, effort via output_config.
"""

import asyncio
import copy
import re
import uuid
from pathlib import Path

import anyio
from anthropic import AsyncAnthropic
from sqlalchemy import func, select

from app.agent.registry import ToolContext, ToolError, anthropic_tools, get_tool, load_tools
from app.agent.tools.tradingview import ensure_tradingview_tools
from app.config import settings
from app.db.models import AgentMessage, AgentSession, ExecutionRun, ToolCall, utcnow
from app.db.session import SessionLocal
from app.events.bus import bus
from app.sandbox import manager
from app.vfs import store

client = AsyncAnthropic(api_key=settings.anthropic_api_key)

SYSTEM_PROMPT = (Path(__file__).parent / "prompts" / "system.md").read_text()
PINE_DOC = (Path(__file__).parent / "prompts" / "pine_v6.md").read_text()
PINE_TRIGGER_RX = re.compile(r"\bpine\b|\.pine\b|tradingview", re.IGNORECASE)

USAGE_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
)

ACTIVE_TURNS: dict[uuid.UUID, asyncio.Task] = {}

INLINE_OUTPUT_CAP = 4000  # chars of tool output kept inline in events/jsonb
# Absolute backstop for any single tool call: run tools bound themselves at
# 1800s + orchestration grace; nothing legitimate exceeds this. Prevents one
# hung handler from freezing the whole turn forever.
TOOL_HARD_TIMEOUT_S = 1950


def start_turn(session_id: uuid.UUID, project_id: uuid.UUID) -> None:
    task = asyncio.create_task(run_agent_turn(session_id, project_id))
    ACTIVE_TURNS[session_id] = task
    task.add_done_callback(lambda _t: ACTIVE_TURNS.pop(session_id, None))


def turn_running(session_id: uuid.UUID) -> bool:
    task = ACTIVE_TURNS.get(session_id)
    return task is not None and not task.done()


async def cancel_turn(session_id: uuid.UUID) -> None:
    task = ACTIVE_TURNS.get(session_id)
    if task is not None and not task.done():
        task.cancel()
    # Kill any sandbox containers this session has in flight.
    async with SessionLocal() as db:
        runs = (
            await db.execute(
                select(ExecutionRun.id).where(
                    ExecutionRun.session_id == session_id,
                    ExecutionRun.status.in_(["queued", "running"]),
                )
            )
        ).scalars().all()
    for rid in runs:
        await anyio.to_thread.run_sync(manager.cancel, str(rid))
    if task is None:
        # Session may be stuck 'running' with no live task (hung turn from a
        # previous process, crash, …) — recover it so the UI unblocks.
        await recover_stuck_session(session_id, reason="cancelled — the turn was no longer active")


async def recover_stuck_session(session_id: uuid.UUID, reason: str) -> None:
    """Force a session out of 'running' and emit terminal events so any
    connected (or reconnecting) SSE client stops waiting. No-op if idle."""
    async with SessionLocal() as db:
        session = (
            await db.execute(select(AgentSession).where(AgentSession.id == session_id))
        ).scalar_one_or_none()
        if session is None or session.status != "running":
            return
        session.status = "error"
        stuck_calls = (
            await db.execute(
                select(ToolCall).where(
                    ToolCall.session_id == session_id, ToolCall.status == "running"
                )
            )
        ).scalars().all()
        for call in stuck_calls:
            call.status = "error"
            call.finished_at = utcnow()
        await db.commit()

    channel = f"session:{session_id}"
    await bus.publish(channel, "turn.error", {"message": reason}, session_id=session_id)
    await bus.publish(channel, "turn.completed", {"usage": None}, session_id=session_id)


async def _next_seq(session_id: uuid.UUID) -> int:
    async with SessionLocal() as db:
        current = (
            await db.execute(
                select(func.max(AgentMessage.seq)).where(AgentMessage.session_id == session_id)
            )
        ).scalar()
    return (current or 0) + 1


async def persist_message(
    session_id: uuid.UUID, role: str, content: list | dict, token_usage: dict | None = None
) -> AgentMessage:
    async with SessionLocal() as db:
        msg = AgentMessage(
            session_id=session_id,
            seq=await _next_seq(session_id),
            role=role,
            content=content,
            token_usage=token_usage,
        )
        db.add(msg)
        await db.commit()
        return msg


async def _load_history(session_id: uuid.UUID) -> list[dict]:
    async with SessionLocal() as db:
        rows = (
            await db.execute(
                select(AgentMessage)
                .where(AgentMessage.session_id == session_id)
                .order_by(AgentMessage.seq)
            )
        ).scalars().all()
    return _repair_tool_pairing([{"role": m.role, "content": m.content} for m in rows])


def _repair_tool_pairing(messages: list[dict]) -> list[dict]:
    """A cancelled/crashed turn can leave an assistant tool_use with no
    tool_result in the next message — the API rejects that history forever.
    Inject synthetic results for any unanswered tool_use so sessions survive
    interruption."""
    repaired: list[dict] = []
    for i, msg in enumerate(messages):
        repaired.append(msg)
        if msg["role"] != "assistant" or not isinstance(msg["content"], list):
            continue
        tool_ids = [b["id"] for b in msg["content"] if isinstance(b, dict) and b.get("type") == "tool_use"]
        if not tool_ids:
            continue
        nxt = messages[i + 1] if i + 1 < len(messages) else None
        answered: set[str] = set()
        if nxt is not None and nxt["role"] == "user" and isinstance(nxt["content"], list):
            answered = {
                b.get("tool_use_id")
                for b in nxt["content"]
                if isinstance(b, dict) and b.get("type") == "tool_result"
            }
        missing = [tid for tid in tool_ids if tid not in answered]
        if not missing:
            continue
        synthetic = [
            {
                "type": "tool_result",
                "tool_use_id": tid,
                "content": "interrupted — the turn was cancelled before this tool finished",
                "is_error": True,
            }
            for tid in missing
        ]
        if nxt is not None and nxt["role"] == "user" and answered:
            # Partial results exist: merge the missing ones into that message.
            nxt["content"] = synthetic + list(nxt["content"])
        else:
            repaired.append({"role": "user", "content": synthetic})
    return repaired


def _with_cache_breakpoint(messages: list[dict]) -> list[dict]:
    """Request-time only: mark the last content block of the newest message so
    the whole conversation prefix caches. Persisted content stays clean."""
    if not messages:
        return messages
    messages = [*messages[:-1], copy.deepcopy(messages[-1])]
    last = messages[-1]
    if isinstance(last["content"], str):
        last["content"] = [{"type": "text", "text": last["content"]}]
    if isinstance(last["content"], list) and last["content"]:
        block = last["content"][-1]
        if isinstance(block, dict) and block.get("type") in ("text", "tool_result", "tool_use"):
            block["cache_control"] = {"type": "ephemeral"}
    return messages


def _accumulate_usage(totals: dict, usage: dict | None) -> dict:
    """Sum per-request usage into per-turn totals (returns a new dict)."""
    if not usage:
        return totals
    merged = dict(totals)
    for key in USAGE_KEYS:
        value = usage.get(key)
        if isinstance(value, int):
            merged[key] = merged.get(key, 0) + value
    return merged


async def _pine_doc_needed(project_id: uuid.UUID, messages: list[dict]) -> bool:
    """Inject the full Pine v6 reference when the project contains .pine files
    or any user message mentions Pine — sticky per session so the system
    prompt prefix stays cache-stable once triggered."""
    for msg in messages:
        if msg["role"] != "user" or not isinstance(msg["content"], list):
            continue
        for block in msg["content"]:
            if (
                isinstance(block, dict)
                and block.get("type") == "text"
                and PINE_TRIGGER_RX.search(block.get("text", ""))
            ):
                return True
    async with SessionLocal() as db:
        tree = await store.get_tree(db, project_id)
    return any(f.path.endswith(".pine") for f in tree)


def _system_blocks(include_pine_doc: bool) -> list[dict]:
    """Frozen base prompt first; optional Pine doc appended so the base block
    prefix-caches either way. cache_control goes on the last block."""
    blocks = [{"type": "text", "text": SYSTEM_PROMPT}]
    if include_pine_doc:
        blocks.append({"type": "text", "text": PINE_DOC})
    blocks[-1]["cache_control"] = {"type": "ephemeral"}
    return blocks


async def _set_session_status(session_id: uuid.UUID, status: str) -> None:
    async with SessionLocal() as db:
        session = (
            await db.execute(select(AgentSession).where(AgentSession.id == session_id))
        ).scalar_one_or_none()
        if session is not None:
            session.status = status
            await db.commit()


async def _run_tool(
    project_id: uuid.UUID, session_id: uuid.UUID, message_id, block, emit
) -> dict:
    tc_id = uuid.uuid4()
    tool_input = dict(block.input) if block.input else {}
    async with SessionLocal() as db:
        db.add(
            ToolCall(
                id=tc_id,
                session_id=session_id,
                message_id=message_id,
                tool_use_id=block.id,
                tool_name=block.name,
                input=tool_input,
            )
        )
        await db.commit()
    await emit(
        "tool_call.started",
        {
            "tool_call_id": str(tc_id),
            "tool_use_id": block.id,
            "tool_name": block.name,
            "input": tool_input,
        },
    )

    tool = get_tool(block.name)
    is_error = False
    try:
        if tool is None:
            raise ToolError(f"unknown tool: {block.name}")
        async with asyncio.timeout(TOOL_HARD_TIMEOUT_S):
            result = await tool.handler(
                ToolContext(project_id=project_id, session_id=session_id, tool_call_id=str(tc_id)),
                tool_input,
            )
    except ToolError as exc:
        result, is_error = str(exc), True
    except TimeoutError:
        result, is_error = (
            f"tool call exceeded the {TOOL_HARD_TIMEOUT_S}s hard limit and was abandoned",
            True,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 — surface to the model, don't kill the turn
        result, is_error = f"tool execution failed: {exc!r}", True

    status = "error" if is_error else "ok"
    async with SessionLocal() as db:
        row = (await db.execute(select(ToolCall).where(ToolCall.id == tc_id))).scalar_one()
        row.status = status
        row.output = {"content": result[:INLINE_OUTPUT_CAP]}
        row.finished_at = utcnow()
        await db.commit()

    await emit(
        "tool_call.completed",
        {"tool_call_id": str(tc_id), "status": status, "output": result[:INLINE_OUTPUT_CAP]},
    )
    # File tools change the tree directly (run tools emit via the runner).
    if not is_error and block.name in ("write_file", "edit_file"):
        await emit("files.changed", {"paths": [tool_input.get("path")]})
    if not is_error and block.name == "fetch_market_data" and tool_input.get("save_to"):
        await emit("files.changed", {"paths": [tool_input["save_to"]]})

    tool_result: dict = {"type": "tool_result", "tool_use_id": block.id, "content": result}
    if is_error:
        tool_result["is_error"] = True
    return tool_result


async def run_agent_turn(session_id: uuid.UUID, project_id: uuid.UUID) -> None:
    channel = f"session:{session_id}"

    async def emit(type_: str, payload: dict) -> None:
        await bus.publish(channel, type_, payload, session_id=session_id)

    load_tools()
    await ensure_tradingview_tools()
    tools = anthropic_tools()
    turn_usage: dict = {}
    final_status = "idle"

    await _set_session_status(session_id, "running")
    await emit("turn.started", {})
    try:
        for iteration in range(settings.agent_max_iterations):
            history = await _load_history(session_id)
            include_pine_doc = await _pine_doc_needed(project_id, history)
            messages = _with_cache_breakpoint(history)
            await emit(
                "turn.progress",
                {"iteration": iteration + 1, "max": settings.agent_max_iterations},
            )

            async with client.messages.stream(
                model=settings.agent_model,
                max_tokens=settings.agent_max_tokens,
                system=_system_blocks(include_pine_doc),
                thinking={"type": "adaptive"},
                output_config={"effort": settings.agent_effort},
                tools=tools,
                messages=messages,
            ) as stream:
                async for event in stream:
                    if event.type == "content_block_delta":
                        if event.delta.type == "text_delta":
                            await emit("message.delta", {"text": event.delta.text})
                        elif event.delta.type == "thinking_delta":
                            await emit("thinking.delta", {"text": event.delta.thinking})
                final = await stream.get_final_message()

            content = [b.model_dump(exclude_none=True) for b in final.content]
            usage = final.usage.model_dump(exclude_none=True) if final.usage else None
            turn_usage = _accumulate_usage(turn_usage, usage)
            assistant_msg = await persist_message(session_id, "assistant", content, usage)

            if final.stop_reason == "tool_use":
                tool_blocks = [b for b in final.content if b.type == "tool_use"]
                results = await asyncio.gather(
                    *[
                        _run_tool(project_id, session_id, assistant_msg.id, block, emit)
                        for block in tool_blocks
                    ]
                )
                # ALL tool_results go back in ONE user message.
                await persist_message(session_id, "user", list(results))
                # The iteration is fully persisted — tell the UI to swap its
                # streaming buffers for the durable transcript.
                await emit("iteration.completed", {})
                continue
            if final.stop_reason == "pause_turn":
                continue
            if final.stop_reason == "refusal":
                await emit(
                    "turn.error",
                    {"message": "The model declined this request (safety refusal)."},
                )
                break
            if final.stop_reason == "max_tokens":
                await emit(
                    "turn.error",
                    {"message": "Response hit the output-token limit; ask to continue."},
                )
                break
            break  # end_turn
        else:
            await emit(
                "turn.error",
                {
                    "message": (
                        f"Stopped after {settings.agent_max_iterations} tool iterations — "
                        "send a message to continue."
                    )
                },
            )
    except asyncio.CancelledError:
        await emit("turn.error", {"message": "cancelled"})
    except Exception as exc:  # noqa: BLE001
        final_status = "error"
        await emit("turn.error", {"message": f"{type(exc).__name__}: {exc}"})
    finally:
        await emit("turn.completed", {"usage": turn_usage or None})
        await _set_session_status(session_id, final_status)
