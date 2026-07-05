"""Tool registry for the agent loop.

Every tool: a strict JSON schema (additionalProperties: false) + an async
handler(ctx, input) -> str. Handlers return the tool_result content; raise
ToolError for model-visible failures (returned with is_error=True)."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field


class ToolError(Exception):
    """A failure the model should see and react to (not a system fault)."""


@dataclass
class ToolContext:
    project_id: uuid.UUID
    session_id: uuid.UUID
    tool_call_id: str  # our DB tool_calls.id (stringified)


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict
    handler: Callable[[ToolContext, dict], Awaitable[str]]
    # Native tools use strict schemas; tools proxied from MCP servers keep
    # their original (non-strict-compliant) schemas.
    strict: bool = True
    extra: dict = field(default_factory=dict)


_TOOLS: dict[str, Tool] = {}


def register(tool: Tool) -> None:
    _TOOLS[tool.name] = tool


def get_tool(name: str) -> Tool | None:
    return _TOOLS.get(name)


def anthropic_tools() -> list[dict]:
    """Tool definitions for the Messages API — deterministic (name-sorted)
    order so the prompt prefix is cache-stable."""
    defs = []
    for name in sorted(_TOOLS):
        tool = _TOOLS[name]
        # `strict` is deliberately NOT sent. Empirically (2026-07-05): the
        # API's strict-grammar compiler accepted our 10 native tools but
        # returned 400 "Schema is too complex for compilation" the moment an
        # 11th tool was added — even a trivial {} schema, strict or not. The
        # cumulative budget makes strict unusable alongside the TradingView
        # proxy tools; handlers validate defensively anyway.
        defs.append(
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
            }
        )
    return defs


def schema(properties: dict, required: list[str]) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


_loaded = False


def load_tools() -> None:
    """Import tool modules exactly once (they self-register)."""
    global _loaded
    if _loaded:
        return
    from app.agent.tools import fs, market_data, pine, run  # noqa: F401

    _loaded = True
