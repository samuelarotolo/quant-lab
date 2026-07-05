"""Databento historical provider: CME futures bars, trades, and top-of-book.

Uses the raw JSON encoding of /v0/timeseries.get_range (no SDK dependency).
Prices arrive as fixed-point 1e-9 integers and timestamps as nanoseconds —
normalizers below convert to the canonical Arrow schemas and are pure so
tests can exercise them without credentials.
"""

import json
from datetime import UTC, datetime

import httpx
import pyarrow as pa

from app.config import settings
from app.data.providers.base import (
    BOOK_L1_ARROW_SCHEMA,
    OHLCV_ARROW_SCHEMA,
    TRADES_ARROW_SCHEMA,
    MarketDataProvider,
    ProviderUnavailable,
)
from app.data.schemas import Capabilities, DataSchema, FetchRequest, Granularity

_RANGE_URL = "https://hist.databento.com/v0/timeseries.get_range"
_DEFAULT_DATASET = "GLBX.MDP3"  # CME Globex MDP 3.0
_TIMEOUT_S = 120.0
_PX_SCALE = 1e-9
_PX_NULL = 9223372036854775807  # INT64_MAX = null price sentinel

_BAR_SCHEMAS: dict[Granularity, str] = {
    Granularity.ONE_DAY: "ohlcv-1d",
    Granularity.ONE_HOUR: "ohlcv-1h",
    Granularity.ONE_MINUTE: "ohlcv-1m",
}
_SIDE_MAP = {"B": "buy", "A": "sell"}


def _px(value) -> float | None:
    """Fixed-point 1e-9 int (possibly stringified) or pretty float → float."""
    if value is None:
        return None
    if isinstance(value, str) and "." in value:
        return float(value)
    as_int = int(value)
    if as_int == _PX_NULL:
        return None
    return as_int * _PX_SCALE


def _ts(record: dict) -> datetime:
    """hd.ts_event nanoseconds (possibly stringified) → aware UTC datetime."""
    raw = record["hd"]["ts_event"]
    if isinstance(raw, str) and not raw.isdigit():
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(UTC)
    return datetime.fromtimestamp(int(raw) / 1e9, tz=UTC)


def ohlcv_to_table(records: list[dict]) -> pa.Table:
    return pa.table(
        {
            "ts": pa.array([_ts(r) for r in records], type=pa.timestamp("us", tz="UTC")),
            "open": pa.array([_px(r["open"]) for r in records], type=pa.float64()),
            "high": pa.array([_px(r["high"]) for r in records], type=pa.float64()),
            "low": pa.array([_px(r["low"]) for r in records], type=pa.float64()),
            "close": pa.array([_px(r["close"]) for r in records], type=pa.float64()),
            "volume": pa.array([float(r["volume"]) for r in records], type=pa.float64()),
        }
    ).cast(OHLCV_ARROW_SCHEMA)


def trades_to_table(records: list[dict]) -> pa.Table:
    return pa.table(
        {
            "ts": pa.array([_ts(r) for r in records], type=pa.timestamp("us", tz="UTC")),
            "price": pa.array([_px(r["price"]) for r in records], type=pa.float64()),
            "size": pa.array([float(r["size"]) for r in records], type=pa.float64()),
            "side": pa.array(
                [_SIDE_MAP.get(r.get("side", ""), "") for r in records], type=pa.string()
            ),
        }
    ).cast(TRADES_ARROW_SCHEMA)


def book_l1_to_table(records: list[dict]) -> pa.Table:
    def level(r: dict) -> dict:
        levels = r.get("levels") or [{}]
        return levels[0]

    return pa.table(
        {
            "ts": pa.array([_ts(r) for r in records], type=pa.timestamp("us", tz="UTC")),
            "bid_px": pa.array([_px(level(r).get("bid_px")) for r in records], type=pa.float64()),
            "bid_sz": pa.array(
                [float(level(r).get("bid_sz") or 0) for r in records], type=pa.float64()
            ),
            "ask_px": pa.array([_px(level(r).get("ask_px")) for r in records], type=pa.float64()),
            "ask_sz": pa.array(
                [float(level(r).get("ask_sz") or 0) for r in records], type=pa.float64()
            ),
        }
    ).cast(BOOK_L1_ARROW_SCHEMA)


def normalize_symbol(symbol: str) -> tuple[str, str]:
    """Map a user symbol to (databento symbol, stype_in).

    Bare roots ("ES") become front-month continuous contracts ("ES.c.0").
    Dotted continuous forms are lower-cased where required ("ES.C.0" →
    "ES.c.0"). Anything else (e.g. a raw contract "ESM6") passes through.
    """
    if "." in symbol:
        parts = symbol.split(".")
        if len(parts) == 3 and parts[1].lower() in ("c", "n", "v"):
            return f"{parts[0]}.{parts[1].lower()}.{parts[2]}", "continuous"
        return symbol, "raw_symbol"
    if symbol.isalpha() and len(symbol) <= 3:
        return f"{symbol}.c.0", "continuous"
    return symbol, "raw_symbol"


class DatabentoProvider(MarketDataProvider):
    name = "databento"
    schemas = frozenset({DataSchema.OHLCV, DataSchema.TRADES, DataSchema.BOOK_L1})
    requires_paid_key = True
    priority = 100  # explicit provider= for OHLCV; sole provider for ticks/L2

    def is_configured(self) -> bool:
        return bool(settings.databento_api_key)

    def capabilities(self) -> Capabilities:
        return Capabilities(
            granularities=list(_BAR_SCHEMAS),
            asset_classes=["futures"],
            max_lookback_days=None,
        )

    def hint(self) -> str:
        return (
            "Set DATABENTO_API_KEY in .env to enable CME futures bars/tick/L2 — "
            "paid, metered by data volume"
        )

    def _databento_schema(self, req: FetchRequest) -> str:
        if req.schema_ == DataSchema.TRADES:
            return "trades"
        if req.schema_ == DataSchema.BOOK_L1:
            return "mbp-1"
        return _BAR_SCHEMAS[req.granularity or Granularity.ONE_DAY]

    async def fetch(self, req: FetchRequest) -> pa.Table:
        if not self.is_configured():
            raise ProviderUnavailable(provider=self.name, reason="not_configured", hint=self.hint())
        assert req.end is not None
        symbol, stype_in = normalize_symbol(req.symbol)
        params = {
            "dataset": req.params.get("dataset", _DEFAULT_DATASET),
            "symbols": req.params.get("symbol", symbol),
            "stype_in": req.params.get("stype_in", stype_in),
            "schema": self._databento_schema(req),
            "start": req.start.isoformat(),
            "end": req.end.isoformat(),
            "encoding": "json",
        }
        try:
            async with httpx.AsyncClient(
                timeout=_TIMEOUT_S, auth=(settings.databento_api_key, "")
            ) as client:
                resp = await client.get(_RANGE_URL, params=params)
                if resp.status_code in (401, 403):
                    raise ProviderUnavailable(
                        provider=self.name,
                        reason="auth_failed",
                        hint="DATABENTO_API_KEY was rejected — check the key and dataset license.",
                    )
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                provider=self.name, reason="fetch_failed", hint=str(exc)
            ) from exc

        records = [json.loads(line) for line in resp.text.splitlines() if line.strip()]
        if req.schema_ == DataSchema.TRADES:
            table = trades_to_table(records) if records else TRADES_ARROW_SCHEMA.empty_table()
        elif req.schema_ == DataSchema.BOOK_L1:
            table = book_l1_to_table(records) if records else BOOK_L1_ARROW_SCHEMA.empty_table()
        else:
            table = ohlcv_to_table(records) if records else OHLCV_ARROW_SCHEMA.empty_table()
        return table.sort_by("ts")
