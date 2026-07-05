"""Shared request/response shapes for the market-data layer."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class DataSchema(StrEnum):
    OHLCV = "ohlcv"
    MACRO_SERIES = "macro_series"
    FILINGS = "filings"
    TRADES = "trades"  # tick-level executed trades
    BOOK_L1 = "book_l1"  # top-of-book quotes (MBP-1)


class Granularity(StrEnum):
    ONE_DAY = "1d"
    ONE_HOUR = "1h"
    ONE_MINUTE = "1m"


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class FetchRequest(BaseModel):
    """A normalized request for one symbol/schema/date-range of market data."""

    model_config = ConfigDict(populate_by_name=True)

    symbol: str = Field(min_length=1)
    schema_: DataSchema = Field(alias="schema")
    granularity: Granularity | None = None
    start: datetime
    end: datetime | None = None
    provider: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("symbol")
    @classmethod
    def _upper_symbol(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("start", "end")
    @classmethod
    def _ensure_utc(cls, v: datetime | None) -> datetime | None:
        return _to_utc(v) if v is not None else None

    @model_validator(mode="after")
    def _default_end(self) -> "FetchRequest":
        if self.end is None:
            self.end = datetime.now(UTC)
        return self


class Capabilities(BaseModel):
    """What a provider can serve; used for routing and status reporting."""

    granularities: list[Granularity] = Field(default_factory=list)
    asset_classes: list[str] = Field(default_factory=list)
    max_lookback_days: int | None = None
