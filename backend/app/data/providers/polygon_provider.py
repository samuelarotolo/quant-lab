"""Polygon.io provider: US equities/options OHLCV aggregates (paid tiers)."""

from datetime import UTC, datetime

import httpx
import pyarrow as pa

from app.config import settings
from app.data.providers._http import get_with_retry
from app.data.providers.base import OHLCV_ARROW_SCHEMA, MarketDataProvider, ProviderUnavailable
from app.data.schemas import Capabilities, DataSchema, FetchRequest, Granularity

_AGGS_URL = "https://api.polygon.io/v2/aggs/ticker/{symbol}/range/1/{timespan}/{start}/{end}"
_TIMESPANS: dict[Granularity, str] = {
    Granularity.ONE_DAY: "day",
    Granularity.ONE_HOUR: "hour",
    Granularity.ONE_MINUTE: "minute",
}
_PAGE_LIMIT = 50_000
_TIMEOUT_S = 60.0


def aggs_to_table(results: list[dict]) -> pa.Table:
    return pa.table(
        {
            "ts": pa.array(
                [datetime.fromtimestamp(r["t"] / 1000, tz=UTC) for r in results],
                type=pa.timestamp("us", tz="UTC"),
            ),
            "open": pa.array([float(r["o"]) for r in results], type=pa.float64()),
            "high": pa.array([float(r["h"]) for r in results], type=pa.float64()),
            "low": pa.array([float(r["l"]) for r in results], type=pa.float64()),
            "close": pa.array([float(r["c"]) for r in results], type=pa.float64()),
            "volume": pa.array([float(r.get("v", 0)) for r in results], type=pa.float64()),
        }
    ).cast(OHLCV_ARROW_SCHEMA)


class PolygonProvider(MarketDataProvider):
    name = "polygon"
    schemas = frozenset({DataSchema.OHLCV})
    requires_paid_key = True
    priority = 90  # behind yfinance/alpaca — reach it explicitly or as last resort

    def is_configured(self) -> bool:
        return bool(settings.polygon_api_key)

    def capabilities(self) -> Capabilities:
        return Capabilities(
            granularities=list(_TIMESPANS),
            asset_classes=["equity", "options"],
            max_lookback_days=None,
        )

    def hint(self) -> str:
        return (
            "Set POLYGON_API_KEY in .env to enable Polygon equities/options aggregates — "
            "paid tiers required for full history"
        )

    async def fetch(self, req: FetchRequest) -> pa.Table:
        if not self.is_configured():
            raise ProviderUnavailable(provider=self.name, reason="not_configured", hint=self.hint())
        assert req.end is not None
        url = _AGGS_URL.format(
            symbol=req.symbol,
            timespan=_TIMESPANS[req.granularity or Granularity.ONE_DAY],
            start=int(req.start.timestamp() * 1000),
            end=int(req.end.timestamp() * 1000),
        )
        params = {
            "adjusted": "true",
            "sort": "asc",
            "limit": _PAGE_LIMIT,
            "apiKey": settings.polygon_api_key,
        }
        results: list[dict] = []
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT_S) as client:
                next_url: str | None = None
                while True:
                    if next_url is None:
                        resp = await get_with_retry(client, url, params)
                    else:
                        resp = await get_with_retry(
                            client, next_url, {"apiKey": settings.polygon_api_key}
                        )
                    payload = resp.json()
                    if payload.get("status") not in (None, "OK", "DELAYED"):
                        raise ProviderUnavailable(
                            provider=self.name,
                            reason="fetch_failed",
                            hint=str(payload.get("error") or payload.get("status")),
                        )
                    results.extend(payload.get("results") or [])
                    next_url = payload.get("next_url")
                    if not next_url:
                        break
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                provider=self.name, reason="fetch_failed", hint=str(exc)
            ) from exc
        if not results:
            return OHLCV_ARROW_SCHEMA.empty_table()
        return aggs_to_table(results).sort_by("ts")
