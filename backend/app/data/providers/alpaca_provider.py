"""OHLCV provider backed by Alpaca Market Data v2 REST (free IEX feed, keys required)."""

from datetime import UTC, datetime

import httpx
import pyarrow as pa

from app.config import settings
from app.data.providers._http import get_with_retry
from app.data.providers.base import OHLCV_ARROW_SCHEMA, MarketDataProvider, ProviderUnavailable
from app.data.schemas import Capabilities, DataSchema, FetchRequest, Granularity

_BARS_URL = "https://data.alpaca.markets/v2/stocks/{symbol}/bars"
_TIMEFRAMES: dict[Granularity, str] = {
    Granularity.ONE_DAY: "1Day",
    Granularity.ONE_HOUR: "1Hour",
    Granularity.ONE_MINUTE: "1Min",
}
_PAGE_LIMIT = 10_000
_TIMEOUT_S = 30.0


def _parse_ts(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(UTC)


def _to_table(bars: list[dict]) -> pa.Table:
    return pa.table(
        {
            "ts": pa.array([_parse_ts(b["t"]) for b in bars], type=pa.timestamp("us", tz="UTC")),
            "open": pa.array([float(b["o"]) for b in bars], type=pa.float64()),
            "high": pa.array([float(b["h"]) for b in bars], type=pa.float64()),
            "low": pa.array([float(b["l"]) for b in bars], type=pa.float64()),
            "close": pa.array([float(b["c"]) for b in bars], type=pa.float64()),
            "volume": pa.array([float(b["v"]) for b in bars], type=pa.float64()),
        }
    ).cast(OHLCV_ARROW_SCHEMA)


class AlpacaProvider(MarketDataProvider):
    name = "alpaca"
    schemas = frozenset({DataSchema.OHLCV})
    requires_paid_key = False
    priority = 60  # fallback after yfinance

    def is_configured(self) -> bool:
        return bool(settings.alpaca_api_key and settings.alpaca_api_secret)

    def capabilities(self) -> Capabilities:
        return Capabilities(
            granularities=list(_TIMEFRAMES),
            asset_classes=["equity", "etf"],
            max_lookback_days=None,
        )

    def hint(self) -> str:
        return "Set ALPACA_API_KEY and ALPACA_API_SECRET in .env (free keys from alpaca.markets)."

    async def fetch(self, req: FetchRequest) -> pa.Table:
        if not self.is_configured():
            raise ProviderUnavailable(
                provider=self.name, reason="not_configured", hint=self.hint()
            )
        end = req.end
        assert end is not None
        headers = {
            "APCA-API-KEY-ID": settings.alpaca_api_key,
            "APCA-API-SECRET-KEY": settings.alpaca_api_secret,
        }
        params: dict[str, str | int] = {
            "timeframe": _TIMEFRAMES[req.granularity or Granularity.ONE_DAY],
            "start": req.start.isoformat(),
            "end": end.isoformat(),
            "adjustment": "split",
            "feed": "iex",
            "limit": _PAGE_LIMIT,
        }
        bars: list[dict] = []
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT_S, headers=headers) as client:
                page_token: str | None = None
                while True:
                    page_params = dict(params)
                    if page_token:
                        page_params["page_token"] = page_token
                    resp = await get_with_retry(
                        client, _BARS_URL.format(symbol=req.symbol), page_params
                    )
                    payload = resp.json()
                    bars.extend(payload.get("bars") or [])
                    page_token = payload.get("next_page_token")
                    if not page_token:
                        break
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                provider=self.name, reason="fetch_failed", hint=str(exc)
            ) from exc
        if not bars:
            return OHLCV_ARROW_SCHEMA.empty_table()
        return _to_table(bars).sort_by("ts")
