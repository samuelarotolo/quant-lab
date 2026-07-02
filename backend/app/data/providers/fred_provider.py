"""Macro-series provider backed by the FRED REST API (free key required)."""

from datetime import UTC, datetime

import httpx
import pyarrow as pa

from app.config import settings
from app.data.providers.base import (
    MACRO_SERIES_ARROW_SCHEMA,
    MarketDataProvider,
    ProviderUnavailable,
)
from app.data.schemas import Capabilities, DataSchema, FetchRequest

_FRED_URL = "https://api.stlouisfed.org/fred/series/observations"
_TIMEOUT_S = 30.0


def _to_table(observations: list[dict]) -> pa.Table:
    timestamps: list[datetime] = []
    values: list[float] = []
    for obs in observations:
        raw = obs.get("value", ".")
        if raw == "." or raw is None:
            continue  # FRED encodes missing observations as "."
        timestamps.append(
            datetime.strptime(obs["date"], "%Y-%m-%d").replace(tzinfo=UTC)
        )
        values.append(float(raw))
    return pa.table(
        {
            "ts": pa.array(timestamps, type=pa.timestamp("us", tz="UTC")),
            "value": pa.array(values, type=pa.float64()),
        }
    ).cast(MACRO_SERIES_ARROW_SCHEMA)


class FredProvider(MarketDataProvider):
    name = "fred"
    schemas = frozenset({DataSchema.MACRO_SERIES})
    requires_paid_key = False
    priority = 50

    def is_configured(self) -> bool:
        return bool(settings.fred_api_key)

    def capabilities(self) -> Capabilities:
        return Capabilities(granularities=[], asset_classes=["macro"], max_lookback_days=None)

    def hint(self) -> str:
        return "Set FRED_API_KEY in .env (free key from https://fred.stlouisfed.org)."

    async def fetch(self, req: FetchRequest) -> pa.Table:
        if not self.is_configured():
            raise ProviderUnavailable(
                provider=self.name, reason="not_configured", hint=self.hint()
            )
        end = req.end
        assert end is not None
        params = {
            "series_id": req.symbol,
            "api_key": settings.fred_api_key,
            "file_type": "json",
            "observation_start": req.start.strftime("%Y-%m-%d"),
            "observation_end": end.strftime("%Y-%m-%d"),
        }
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT_S) as client:
                resp = await client.get(_FRED_URL, params=params)
                resp.raise_for_status()
                payload = resp.json()
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                provider=self.name, reason="fetch_failed", hint=str(exc)
            ) from exc
        observations = payload.get("observations", [])
        return _to_table(observations)
