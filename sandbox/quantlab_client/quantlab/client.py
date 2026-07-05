"""HTTP client for the quant-lab data layer (sandbox-side).

The backend streams Arrow IPC; no API keys ever enter the sandbox — auth is a
per-run bearer token injected as QUANTLAB_RUN_TOKEN."""

import io
import os
from datetime import datetime

import httpx
import pandas as pd
import pyarrow as pa
import pyarrow.ipc

from quantlab.errors import AuthError, ProviderUnavailableError, QuantlabError

_TIMEOUT = httpx.Timeout(300.0, connect=10.0)


def _base_url() -> str:
    url = os.environ.get("QUANTLAB_API_URL")
    if not url:
        raise QuantlabError("QUANTLAB_API_URL not set — are you running inside the sandbox?")
    return url.rstrip("/")


def _headers() -> dict[str, str]:
    token = os.environ.get("QUANTLAB_RUN_TOKEN")
    if not token:
        raise AuthError("QUANTLAB_RUN_TOKEN not set — are you running inside the sandbox?")
    return {"Authorization": f"Bearer {token}"}


def _to_iso(value: str | datetime) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def query(
    symbol: str,
    schema: str,
    granularity: str | None = None,
    start: str | datetime | None = None,
    end: str | datetime | None = None,
    provider: str | None = None,
    params: dict | None = None,
) -> pa.Table:
    """Low-level fetch. Returns a pyarrow Table in the canonical schema."""
    body: dict = {"symbol": symbol, "schema": schema, "params": params or {}}
    if granularity:
        body["granularity"] = granularity
    if start:
        body["start"] = _to_iso(start)
    if end:
        body["end"] = _to_iso(end)
    if provider:
        body["provider"] = provider

    resp = httpx.post(
        f"{_base_url()}/internal/data/query", json=body, headers=_headers(), timeout=_TIMEOUT
    )
    if resp.status_code == 402:
        detail = resp.json()
        raise ProviderUnavailableError(
            provider=detail.get("provider", "unknown"),
            reason=detail.get("reason", "unavailable"),
            hint=detail.get("hint", ""),
            alternatives=detail.get("alternatives", []),
        )
    if resp.status_code == 401:
        raise AuthError("run token rejected — the run may have finished")
    resp.raise_for_status()
    return pyarrow.ipc.open_stream(io.BytesIO(resp.content)).read_all()


def ohlcv(
    symbol: str,
    granularity: str = "1d",
    start: str | datetime = "2015-01-01",
    end: str | datetime | None = None,
    provider: str | None = None,
    as_arrow: bool = False,
):
    """OHLCV candles as a pandas DataFrame indexed by UTC timestamp
    (columns: open, high, low, close, volume)."""
    table = query(symbol, "ohlcv", granularity=granularity, start=start, end=end, provider=provider)
    if as_arrow:
        return table
    df = table.to_pandas()
    return df.set_index("ts").sort_index()


def trades(
    symbol: str,
    start: str | datetime,
    end: str | datetime | None = None,
    provider: str | None = None,
) -> pd.DataFrame:
    """Tick-level trades (price, size, side) indexed by UTC timestamp.
    Requires a tick provider (Databento for CME futures). Ranges are cached
    per day — keep them short; a single liquid day is millions of rows."""
    table = query(symbol, "trades", start=start, end=end, provider=provider)
    return table.to_pandas().set_index("ts").sort_index()


def book_l1(
    symbol: str,
    start: str | datetime,
    end: str | datetime | None = None,
    provider: str | None = None,
) -> pd.DataFrame:
    """Top-of-book quotes (bid_px, bid_sz, ask_px, ask_sz) indexed by UTC
    timestamp (MBP-1). Same provider/caching caveats as trades()."""
    table = query(symbol, "book_l1", start=start, end=end, provider=provider)
    return table.to_pandas().set_index("ts").sort_index()


def fred(
    series_id: str,
    start: str | datetime = "2000-01-01",
    end: str | datetime | None = None,
) -> pd.Series:
    """A FRED macro series as a pandas Series indexed by UTC timestamp."""
    table = query(series_id, "macro_series", start=start, end=end)
    df = table.to_pandas().set_index("ts").sort_index()
    series = df["value"]
    series.name = series_id
    return series


def edgar_filings(
    ticker: str,
    form: str | None = None,
    limit: int = 20,
    start: str | datetime = "2000-01-01",
) -> pd.DataFrame:
    """Recent SEC EDGAR filings for a ticker (accession, form, filed_at, title, url)."""
    params: dict = {"limit": limit}
    if form:
        params["form"] = form
    table = query(ticker, "filings", start=start, params=params)
    return table.to_pandas()


def providers() -> list[dict]:
    """Status of every data provider (configured / requires paid key / hint)."""
    resp = httpx.get(f"{_base_url()}/internal/data/providers", headers=_headers(), timeout=30.0)
    resp.raise_for_status()
    return resp.json()
