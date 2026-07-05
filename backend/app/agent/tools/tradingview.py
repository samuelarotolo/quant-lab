"""TradingView tools, proxied from the tradingview-mcp HTTP bridge.

A curated allowlist (not all 78 bridge tools) keeps the agent prompt lean:
real Pine compilation + error readback, strategy-tester results, chart
control, and live quotes. Registered lazily on the first turn after the
bridge answers; if TRADINGVIEW_MCP_URL is unset the module is inert.
"""

import asyncio
import json
import logging

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.agent.registry import Tool, ToolContext, ToolError, register
from app.config import settings

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_S = 10
DESCRIPTION_CAP = 900

# name -> usage hint appended to the bridge's own description.
ALLOWED_TOOLS: dict[str, str] = {
    "tv_health_check": "Call first if other TradingView tools fail — verifies the desktop bridge.",
    "tv_launch": (
        "Starts TradingView Desktop with CDP when tv_health_check reports it isn't running. "
        "Tell the user you're launching their TradingView app."
    ),
    "chart_get_state": "Call once before other chart reads to get symbol/timeframe/indicators.",
    "chart_set_symbol": "",
    "chart_set_timeframe": "",
    "quote_get": "Real-time quote from the live chart.",
    "pine_set_source": (
        "Inject a Pine script into the TradingView editor. Pair with pine_smart_compile "
        "to truly validate .pine files after lint_pine passes."
    ),
    "pine_smart_compile": "The authoritative Pine check — real TradingView compilation.",
    "pine_get_errors": "",
    "pine_get_console": "",
    "data_get_strategy_results": (
        "Strategy-tester metrics from TradingView's engine for the compiled strategy — "
        "use to cross-check sandbox backtests."
    ),
}

_loaded = False
_warned = False

_PRIMITIVES = ("string", "number", "integer", "boolean")
_MAX_ENUM = 24


def _sanitize_schema(schema: dict) -> dict:
    """Flatten an MCP inputSchema to one level of primitive properties.

    Raw bridge schemas nest objects/oneOf several levels deep; the Messages
    API compiles every tool schema into a grammar and rejects the whole
    request with 'Schema is too complex for compilation' once the combined
    tool list crosses its limit. These tools are strict=False, so nested
    detail buys nothing — descriptions carry the semantics."""
    properties: dict[str, dict] = {}
    for name, spec in (schema.get("properties") or {}).items():
        if not isinstance(spec, dict):
            spec = {}
        kind = spec.get("type", "string")
        if isinstance(kind, list):
            kind = next((k for k in kind if k in _PRIMITIVES), "string")
        clean: dict = {}
        if kind in _PRIMITIVES:
            clean["type"] = kind
            enum = spec.get("enum")
            if isinstance(enum, list) and 0 < len(enum) <= _MAX_ENUM:
                clean["enum"] = enum
        elif kind == "array":
            clean["type"] = "array"
            clean["items"] = {"type": "string"}
        else:  # object / unions / anything exotic → permissive object
            clean["type"] = "object"
        description = spec.get("description")
        if isinstance(description, str) and description:
            clean["description"] = description[:250]
        properties[name] = clean
    required = [r for r in schema.get("required", []) if r in properties]
    out: dict = {"type": "object", "properties": properties}
    if required:
        out["required"] = required
    return out


async def _call_bridge(tool_name: str, arguments: dict) -> str:
    url = settings.tradingview_mcp_url
    try:
        async with asyncio.timeout(settings.tradingview_mcp_timeout_s):
            async with streamablehttp_client(url) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool(tool_name, arguments=arguments or {})
    except TimeoutError:
        raise ToolError(
            f"TradingView bridge timed out after {settings.tradingview_mcp_timeout_s}s — "
            "is TradingView Desktop running? (tv_health_check)"
        ) from None
    except Exception as exc:  # noqa: BLE001 — bridge down is a model-visible condition
        raise ToolError(f"TradingView bridge unreachable: {exc}") from None

    texts = [block.text for block in result.content if getattr(block, "text", None)]
    output = "\n".join(texts).strip()
    if not output and result.structuredContent is not None:
        output = json.dumps(result.structuredContent)
    if result.isError:
        raise ToolError(output or f"{tool_name} failed with no error detail")
    return output or "(empty response)"


def _make_handler(tool_name: str):
    async def handler(ctx: ToolContext, inp: dict) -> str:
        return await _call_bridge(tool_name, inp)

    return handler


async def ensure_tradingview_tools() -> None:
    """Register allowlisted bridge tools once. Safe to call every turn: no-op
    when unconfigured, already loaded, or (with a throttled warning) when the
    bridge is down — the turn proceeds without TradingView tools."""
    global _loaded, _warned
    if _loaded or not settings.tradingview_mcp_url:
        return
    try:
        async with asyncio.timeout(CONNECT_TIMEOUT_S):
            async with streamablehttp_client(settings.tradingview_mcp_url) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    listed = await session.list_tools()
    except Exception as exc:  # noqa: BLE001
        if not _warned:
            logger.warning(
                "TradingView MCP bridge not reachable at %s (%s) — agent runs without "
                "TradingView tools; will retry next turn",
                settings.tradingview_mcp_url,
                exc,
            )
            _warned = True
        return

    available = {t.name: t for t in listed.tools}
    for name, hint in ALLOWED_TOOLS.items():
        tool = available.get(name)
        if tool is None:
            logger.warning("TradingView bridge doesn't expose expected tool %s", name)
            continue
        description = (tool.description or "").strip()[:DESCRIPTION_CAP]
        if hint:
            description = f"{description} {hint}".strip()
        register(
            Tool(
                name=name,
                description=f"[TradingView live] {description}",
                input_schema=_sanitize_schema(tool.inputSchema or {}),
                handler=_make_handler(name),
                strict=False,
            )
        )
    _loaded = True
    logger.info(
        "registered %d TradingView tools from %s",
        len(ALLOWED_TOOLS.keys() & available.keys()),
        settings.tradingview_mcp_url,
    )
