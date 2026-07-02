"""OHLCV provider backed by Yahoo Finance via the yfinance package (no key needed)."""

from datetime import datetime

import anyio.to_thread
import pandas as pd
import pyarrow as pa
import yfinance as yf
from tenacity import retry, stop_after_attempt, wait_exponential

from app.data.providers.base import OHLCV_ARROW_SCHEMA, MarketDataProvider, ProviderUnavailable
from app.data.schemas import Capabilities, DataSchema, FetchRequest, Granularity

_YF_INTERVALS: dict[Granularity, str] = {
    Granularity.ONE_DAY: "1d",
    Granularity.ONE_HOUR: "1h",
    Granularity.ONE_MINUTE: "1m",
}
_RETRY_ATTEMPTS = 3
_OHLCV_COLUMNS = ("Open", "High", "Low", "Close", "Volume")


@retry(
    stop=stop_after_attempt(_RETRY_ATTEMPTS),
    wait=wait_exponential(multiplier=0.5, max=5),
    reraise=True,
)
def _download(symbol: str, interval: str, start: datetime, end: datetime) -> pa.Table:
    """Blocking download + normalization to the canonical OHLCV Arrow table."""
    df = yf.download(
        symbol,
        start=start,
        end=end,
        interval=interval,
        progress=False,
        auto_adjust=True,
        threads=False,
    )
    if df is None or df.empty:
        return OHLCV_ARROW_SCHEMA.empty_table()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    index = df.index
    index = index.tz_localize("UTC") if index.tz is None else index.tz_convert("UTC")
    normalized = df.set_axis(index).sort_index()
    normalized = normalized.dropna(subset=[c for c in _OHLCV_COLUMNS if c in normalized.columns])
    table = pa.table(
        {
            "ts": pa.array(normalized.index, type=pa.timestamp("us", tz="UTC")),
            "open": pa.array(normalized["Open"].astype("float64")),
            "high": pa.array(normalized["High"].astype("float64")),
            "low": pa.array(normalized["Low"].astype("float64")),
            "close": pa.array(normalized["Close"].astype("float64")),
            "volume": pa.array(normalized["Volume"].astype("float64")),
        }
    )
    return table.cast(OHLCV_ARROW_SCHEMA)


class YFinanceProvider(MarketDataProvider):
    name = "yfinance"
    schemas = frozenset({DataSchema.OHLCV})
    requires_paid_key = False
    priority = 50

    def is_configured(self) -> bool:
        return True

    def capabilities(self) -> Capabilities:
        return Capabilities(
            granularities=list(_YF_INTERVALS),
            asset_classes=["equity", "etf", "index", "fx", "crypto"],
            max_lookback_days=None,
        )

    def hint(self) -> str:
        return "No configuration needed — yfinance uses Yahoo Finance public endpoints."

    async def fetch(self, req: FetchRequest) -> pa.Table:
        granularity = req.granularity or Granularity.ONE_DAY
        interval = _YF_INTERVALS[granularity]
        end = req.end
        assert end is not None  # FetchRequest defaults end to now
        try:
            return await anyio.to_thread.run_sync(_download, req.symbol, interval, req.start, end)
        except Exception as exc:
            raise ProviderUnavailable(
                provider=self.name, reason="fetch_failed", hint=str(exc)
            ) from exc
