"""Provider abstraction, canonical Arrow schemas, and the provider registry."""

from abc import ABC, abstractmethod

import pyarrow as pa

from app.data.schemas import Capabilities, DataSchema, FetchRequest

OHLCV_ARROW_SCHEMA = pa.schema(
    [
        pa.field("ts", pa.timestamp("us", tz="UTC")),
        pa.field("open", pa.float64()),
        pa.field("high", pa.float64()),
        pa.field("low", pa.float64()),
        pa.field("close", pa.float64()),
        pa.field("volume", pa.float64()),
    ]
)

MACRO_SERIES_ARROW_SCHEMA = pa.schema(
    [
        pa.field("ts", pa.timestamp("us", tz="UTC")),
        pa.field("value", pa.float64()),
    ]
)

FILINGS_ARROW_SCHEMA = pa.schema(
    [
        pa.field("accession", pa.string()),
        pa.field("form", pa.string()),
        pa.field("filed_at", pa.timestamp("us", tz="UTC")),
        pa.field("title", pa.string()),
        pa.field("url", pa.string()),
    ]
)

TRADES_ARROW_SCHEMA = pa.schema(
    [
        pa.field("ts", pa.timestamp("us", tz="UTC")),
        pa.field("price", pa.float64()),
        pa.field("size", pa.float64()),
        pa.field("side", pa.string()),  # "buy" / "sell" / "" (aggressor unknown)
    ]
)

BOOK_L1_ARROW_SCHEMA = pa.schema(
    [
        pa.field("ts", pa.timestamp("us", tz="UTC")),
        pa.field("bid_px", pa.float64()),
        pa.field("bid_sz", pa.float64()),
        pa.field("ask_px", pa.float64()),
        pa.field("ask_sz", pa.float64()),
    ]
)

ARROW_SCHEMAS: dict[DataSchema, pa.Schema] = {
    DataSchema.OHLCV: OHLCV_ARROW_SCHEMA,
    DataSchema.MACRO_SERIES: MACRO_SERIES_ARROW_SCHEMA,
    DataSchema.FILINGS: FILINGS_ARROW_SCHEMA,
    DataSchema.TRADES: TRADES_ARROW_SCHEMA,
    DataSchema.BOOK_L1: BOOK_L1_ARROW_SCHEMA,
}


class ProviderUnavailable(Exception):
    """Raised when a provider cannot serve a request. Never surfaces as a bare 500."""

    def __init__(
        self,
        provider: str,
        reason: str,
        alternatives: list[str] | None = None,
        hint: str = "",
    ) -> None:
        self.provider = provider
        self.reason = reason
        self.alternatives = alternatives or []
        self.hint = hint
        super().__init__(f"provider '{provider}' unavailable: {reason}")


class MarketDataProvider(ABC):
    """Base class for all market-data providers."""

    name: str
    schemas: frozenset[DataSchema]
    requires_paid_key: bool = False
    priority: int = 100  # lower number = preferred

    @abstractmethod
    def is_configured(self) -> bool:
        """True when required credentials (if any) are present."""

    @abstractmethod
    def capabilities(self) -> Capabilities:
        """Granularities and asset classes this provider can serve."""

    @abstractmethod
    async def fetch(self, req: FetchRequest) -> pa.Table:
        """Fetch data conforming to the canonical Arrow schema for req.schema_."""

    @abstractmethod
    def hint(self) -> str:
        """Human-readable instructions for enabling this provider."""


PROVIDERS: dict[str, MarketDataProvider] = {}


def register(provider: MarketDataProvider) -> MarketDataProvider:
    PROVIDERS[provider.name] = provider
    return provider
