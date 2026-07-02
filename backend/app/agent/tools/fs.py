"""File tools: operate on the project's virtual file system (never raw disk)."""

import fnmatch
import re

from app.agent.registry import Tool, ToolContext, ToolError, register, schema
from app.db.session import SessionLocal
from app.vfs import store

READ_CAP = 256_000  # chars returned to the model per read
GREP_FILE_CAP = 512 * 1024
GREP_MATCH_CAP = 100


async def _read_file(ctx: ToolContext, inp: dict) -> str:
    async with SessionLocal() as db:
        try:
            head, content = await store.read_file(db, ctx.project_id, inp["path"])
        except store.NotFound:
            raise ToolError(f"file not found: {inp['path']}") from None
        except store.InvalidPath as exc:
            raise ToolError(str(exc)) from None
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return f"<binary file: {head.path}, {head.size_bytes} bytes, mime={head.mime}>"
    if len(text) > READ_CAP:
        return text[:READ_CAP] + f"\n... <truncated: file is {len(text)} chars>"
    return text


async def _write_file(ctx: ToolContext, inp: dict) -> str:
    async with SessionLocal() as db:
        try:
            head = await store.write_file(
                db, ctx.project_id, inp["path"], inp["content"].encode("utf-8"), created_by="agent"
            )
        except store.InvalidPath as exc:
            raise ToolError(str(exc)) from None
        await db.commit()
    return f"wrote {head.path} (version {head.version}, {head.size_bytes} bytes)"


async def _edit_file(ctx: ToolContext, inp: dict) -> str:
    path, old, new = inp["path"], inp["old_string"], inp["new_string"]
    if old == new:
        raise ToolError("old_string and new_string are identical")
    async with SessionLocal() as db:
        try:
            head, content = await store.read_file(db, ctx.project_id, path)
        except store.NotFound:
            raise ToolError(f"file not found: {path}") from None
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            raise ToolError(f"{path} is binary — cannot str-replace") from None

        count = text.count(old)
        if count == 0:
            preview = text[:2000]
            raise ToolError(
                f"old_string not found in {path}. The file may have changed. "
                f"Current content starts with:\n{preview}"
            )
        if count > 1:
            raise ToolError(
                f"old_string matches {count} times in {path} — provide more surrounding "
                "context to make it unique"
            )
        updated = text.replace(old, new, 1)
        head = await store.write_file(
            db, ctx.project_id, path, updated.encode("utf-8"), created_by="agent"
        )
        await db.commit()
    return f"edited {path} (now version {head.version})"


async def _glob(ctx: ToolContext, inp: dict) -> str:
    pattern = inp.get("pattern") or "*"
    async with SessionLocal() as db:
        tree = await store.get_tree(db, ctx.project_id)
    paths = [f.path for f in tree if fnmatch.fnmatch(f.path, pattern)]
    if not paths:
        return f"no files match {pattern!r}" + ("" if tree else " (project is empty)")
    return "\n".join(paths[:500])


async def _grep(ctx: ToolContext, inp: dict) -> str:
    try:
        rx = re.compile(inp["pattern"])
    except re.error as exc:
        raise ToolError(f"invalid regex: {exc}") from None
    path_filter = inp.get("path_glob") or "*"

    async with SessionLocal() as db:
        tree = await store.get_tree(db, ctx.project_id)
        matches: list[str] = []
        for f in tree:
            if not fnmatch.fnmatch(f.path, path_filter) or f.size_bytes > GREP_FILE_CAP:
                continue
            content = await store.get_blob(f.blob_sha)
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError:
                continue
            for lineno, line in enumerate(text.splitlines(), 1):
                if rx.search(line):
                    matches.append(f"{f.path}:{lineno}: {line.strip()[:200]}")
                    if len(matches) >= GREP_MATCH_CAP:
                        return "\n".join(matches) + "\n... <match cap reached>"
    return "\n".join(matches) if matches else "no matches"


register(
    Tool(
        name="read_file",
        description=(
            "Read a file from the project workspace. Call this before editing any file "
            "you haven't already read this session."
        ),
        input_schema=schema(
            {"path": {"type": "string", "description": "workspace-relative path"}}, ["path"]
        ),
        handler=_read_file,
    )
)
register(
    Tool(
        name="write_file",
        description=(
            "Create or fully overwrite a file in the project workspace. For small changes "
            "to an existing file, prefer edit_file."
        ),
        input_schema=schema(
            {
                "path": {"type": "string"},
                "content": {"type": "string", "description": "full file content (UTF-8)"},
            },
            ["path", "content"],
        ),
        handler=_write_file,
    )
)
register(
    Tool(
        name="edit_file",
        description=(
            "Replace exactly one occurrence of old_string with new_string in a file. "
            "old_string must be unique in the file — include surrounding lines for context."
        ),
        input_schema=schema(
            {
                "path": {"type": "string"},
                "old_string": {"type": "string"},
                "new_string": {"type": "string"},
            },
            ["path", "old_string", "new_string"],
        ),
        handler=_edit_file,
    )
)
register(
    Tool(
        name="glob",
        description="List workspace files matching a glob pattern (e.g. '*.py', 'src/*.pine').",
        input_schema=schema({"pattern": {"type": "string"}}, ["pattern"]),
        handler=_glob,
    )
)
register(
    Tool(
        name="grep",
        description=(
            "Search file contents with a regex. Call this to locate code before reading "
            "whole files. Optional path_glob narrows which files are searched."
        ),
        input_schema=schema(
            {
                "pattern": {"type": "string", "description": "Python regex"},
                "path_glob": {
                    "type": ["string", "null"],
                    "description": "optional file filter, e.g. '*.py'",
                },
            },
            ["pattern"],
        ),
        handler=_grep,
    )
)
