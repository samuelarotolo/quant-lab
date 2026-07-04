"""Pine Script tools: lint workspace .pine files, search the example library."""

import json

from app.agent.registry import Tool, ToolContext, ToolError, register, schema
from app.db.session import SessionLocal
from app.pine.examples import search_examples
from app.pine.linter import lint
from app.vfs import store

MAX_SEARCH_RESULTS = 5


async def _lint_pine(ctx: ToolContext, inp: dict) -> str:
    path = inp["path"]
    async with SessionLocal() as db:
        try:
            _head, content = await store.read_file(db, ctx.project_id, path)
        except store.NotFound:
            raise ToolError(f"file not found: {path}") from None
        except store.InvalidPath as exc:
            raise ToolError(str(exc)) from None
    try:
        source = content.decode("utf-8")
    except UnicodeDecodeError:
        raise ToolError(f"{path} is not a text file") from None

    issues = lint(source)
    if not issues:
        return json.dumps({"path": path, "status": "clean", "issues": []})
    errors = sum(1 for i in issues if i.severity == "error")
    return json.dumps(
        {
            "path": path,
            "status": "issues_found",
            "error_count": errors,
            "warning_count": len(issues) - errors,
            "issues": [i.to_dict() for i in issues],
        }
    )


async def _search_pine_examples(ctx: ToolContext, inp: dict) -> str:
    query = inp["query"].strip()
    if not query:
        raise ToolError("query is empty")
    limit = min(int(inp.get("max_results") or 3), MAX_SEARCH_RESULTS)
    async with SessionLocal() as db:
        matches, mode = await search_examples(db, query, limit=limit)
    if not matches:
        return json.dumps(
            {
                "query": query,
                "matches": [],
                "note": "no examples matched — the library may not be seeded (make seed-pine)",
            }
        )
    return json.dumps(
        {
            "query": query,
            "search_mode": mode,
            "matches": [
                {
                    "title": m.title,
                    "tags": m.tags,
                    "description": m.description,
                    "body": m.body,
                }
                for m in matches
            ],
        }
    )


register(
    Tool(
        name="lint_pine",
        description=(
            "Lint a Pine Script file in the workspace for v6 correctness: legacy v4/v5 "
            "API usage, missing version pragma, unbalanced delimiters, plot calls in "
            "local scope, undeclared `:=` targets, repainting request.security. Call "
            "this after every write/edit of a .pine file and fix reported errors."
        ),
        input_schema=schema(
            {"path": {"type": "string", "description": "workspace-relative .pine path"}},
            ["path"],
        ),
        handler=_lint_pine,
    )
)
register(
    Tool(
        name="search_pine_examples",
        description=(
            "Search the curated Pine v6 example library semantically (strategies, "
            "indicators, MTF idioms, drawing objects, alerts, position sizing). Call "
            "this before writing non-trivial Pine to ground your code in a working "
            "v6 pattern."
        ),
        input_schema=schema(
            {
                "query": {
                    "type": "string",
                    "description": "what you need, e.g. 'ATR trailing stop strategy exit'",
                },
                "max_results": {
                    "type": ["integer", "null"],
                    "description": "how many examples to return (default 3, max 5)",
                },
            },
            ["query"],
        ),
        handler=_search_pine_examples,
    )
)
