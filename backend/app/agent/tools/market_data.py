"""fetch_market_data: warm the data cache and drop a parquet into the workspace.

For heavy analysis the model should use `import quantlab as ql` inside
run_python instead — this tool is for discovery, cache-warming, and previews."""

import io
import json

import anyio
import pyarrow.parquet as pq

from app.agent.registry import Tool, ToolContext, ToolError, register, schema
from app.config import settings
from app.data import service
from app.data.providers.base import ProviderUnavailable
from app.data.schemas import FetchRequest
from app.db.session import SessionLocal
from app.vfs import store


def _live_providers_blurb() -> str:
    live = ["yfinance (OHLCV 1d/1h/1m, no key)", "fred (macro series)", "edgar (SEC filings)"]
    if settings.alpaca_api_key:
        live.append("alpaca (OHLCV)")
    paid = [
        "databento (CME futures tick/L2)"
        + (" — key set, lands Phase 3" if settings.databento_api_key else " — requires paid key"),
        "polygon (equities/options)"
        + (" — key set, lands Phase 3" if settings.polygon_api_key else " — requires paid key"),
    ]
    return "Live providers: " + "; ".join(live) + ". Unavailable: " + "; ".join(paid) + "."


async def _fetch_market_data(ctx: ToolContext, inp: dict) -> str:
    params: dict = {}
    if inp.get("form"):
        params["form"] = inp["form"]
    if inp.get("limit"):
        params["limit"] = inp["limit"]

    req = FetchRequest(
        symbol=inp["symbol"],
        schema=inp["data_schema"],
        granularity=inp.get("granularity"),
        start=inp["start"],
        end=inp.get("end"),
        provider=inp.get("provider"),
        params=params,
    )
    async with SessionLocal() as db:
        try:
            table = await service.fetch(db, req)
        except ProviderUnavailable as exc:
            raise ToolError(
                json.dumps(
                    {
                        "error": "provider_unavailable",
                        "provider": exc.provider,
                        "reason": exc.reason,
                        "alternatives": exc.alternatives,
                        "hint": exc.hint,
                    }
                )
            ) from None
        await db.commit()

    save_to = inp.get("save_to")
    saved = None
    if save_to:
        buf = io.BytesIO()
        await anyio.to_thread.run_sync(pq.write_table, table, buf)
        async with SessionLocal() as db:
            head = await store.write_file(
                db, ctx.project_id, save_to, buf.getvalue(), created_by="agent"
            )
            await db.commit()
        saved = head.path

    df = table.to_pandas()
    preview = {
        "rows": len(df),
        "columns": list(df.columns),
        "head": df.head(3).to_dict(orient="records"),
        "tail": df.tail(3).to_dict(orient="records"),
        "saved_to": saved,
        "note": (
            "Data is cached server-side; scripts can load the same data with "
            "quantlab (ql.ohlcv/ql.fred/ql.edgar_filings) or read the saved parquet."
        ),
    }
    return json.dumps(preview, default=str)


register(
    Tool(
        name="fetch_market_data",
        description=(
            "Fetch market data through the unified data layer (cached server-side; fetched "
            "once, reused forever). Call this to check availability/preview data or to save "
            "a parquet snapshot into the workspace via save_to. For analysis inside scripts, "
            "prefer `import quantlab as ql`. " + _live_providers_blurb()
        ),
        input_schema=schema(
            {
                "symbol": {
                    "type": "string",
                    "description": "ticker (SPY), FRED series id (DGS10), or futures symbol",
                },
                "data_schema": {
                    "type": "string",
                    "enum": ["ohlcv", "macro_series", "filings"],
                },
                "granularity": {
                    "type": ["string", "null"],
                    "description": "1d, 1h, or 1m — required for ohlcv",
                },
                "start": {"type": "string", "description": "ISO date, e.g. 2020-01-01"},
                "end": {"type": ["string", "null"], "description": "ISO date; default now"},
                "provider": {
                    "type": ["string", "null"],
                    "description": "force a provider; usually omit for auto-routing",
                },
                "save_to": {
                    "type": ["string", "null"],
                    "description": "optional workspace path to save a .parquet snapshot",
                },
                "form": {
                    "type": ["string", "null"],
                    "description": "filings only: SEC form filter, e.g. 10-K",
                },
                "limit": {
                    "type": ["integer", "null"],
                    "description": "filings only: max results (default 20)",
                },
            },
            ["symbol", "data_schema", "start"],
        ),
        handler=_fetch_market_data,
    )
)
