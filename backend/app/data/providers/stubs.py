"""Stub providers for paid data sources whose fetch paths land in Phase 3."""

import pyarrow as pa

from app.config import settings
from app.data.providers.base import MarketDataProvider, ProviderUnavailable
from app.data.schemas import Capabilities, DataSchema, FetchRequest, Granularity

_NOT_IMPLEMENTED_HINT = "Databento/Polygon fetch lands in Phase 3."


class _StubProvider(MarketDataProvider):
    """Shared behavior: unconfigured → not_configured; configured → not_implemented."""

    schemas = frozenset({DataSchema.OHLCV})
    requires_paid_key = True

    def _api_key(self) -> str:
        raise NotImplementedError

    def is_configured(self) -> bool:
        return bool(self._api_key())

    async def fetch(self, req: FetchRequest) -> pa.Table:
        if not self.is_configured():
            raise ProviderUnavailable(
                provider=self.name, reason="not_configured", hint=self.hint()
            )
        raise ProviderUnavailable(
            provider=self.name, reason="not_implemented", hint=_NOT_IMPLEMENTED_HINT
        )


class DatabentoProvider(_StubProvider):
    name = "databento"
    priority = 100

    def _api_key(self) -> str:
        return settings.databento_api_key

    def capabilities(self) -> Capabilities:
        return Capabilities(
            granularities=list(Granularity),
            asset_classes=["futures"],
            max_lookback_days=None,
        )

    def hint(self) -> str:
        return (
            "Set DATABENTO_API_KEY in .env to enable CME futures tick/L2 data — "
            "paid subscription required"
        )


class PolygonProvider(_StubProvider):
    name = "polygon"
    priority = 100

    def _api_key(self) -> str:
        return settings.polygon_api_key

    def capabilities(self) -> Capabilities:
        return Capabilities(
            granularities=list(Granularity),
            asset_classes=["equity", "options"],
            max_lookback_days=None,
        )

    def hint(self) -> str:
        return (
            "Set POLYGON_API_KEY in .env to enable Polygon equities/options aggregates — "
            "paid tiers required for full history and real-time data"
        )
