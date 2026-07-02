"""Data service: provider routing plus partitioned parquet caching.

Partition rules: OHLCV 1d and all MACRO_SERIES → yearly partitions ("2024");
OHLCV 1h/1m → monthly partitions ("2024-06"). Past partitions are immutable;
the current partition goes stale after 24h (yearly) or 1h (monthly).
"""

from datetime import UTC, datetime, timedelta

import pyarrow as pa
import pyarrow.compute as pc
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data import cache
from app.data.providers import PROVIDERS
from app.data.providers.base import ARROW_SCHEMAS, MarketDataProvider, ProviderUnavailable
from app.data.schemas import DataSchema, FetchRequest, Granularity
from app.db.models import Dataset

_YEARLY_TTL = timedelta(hours=24)
_MONTHLY_TTL = timedelta(hours=1)


def _configured_names(schema: DataSchema, exclude: str = "") -> list[str]:
    return sorted(
        p.name
        for p in PROVIDERS.values()
        if schema in p.schemas and p.is_configured() and p.name != exclude
    )


def _select_provider(req: FetchRequest) -> MarketDataProvider:
    schema = req.schema_
    if req.provider:
        provider = PROVIDERS.get(req.provider)
        if provider is None:
            raise ProviderUnavailable(
                provider=req.provider,
                reason="unknown_provider",
                alternatives=_configured_names(schema),
                hint=f"Known providers: {', '.join(sorted(PROVIDERS))}.",
            )
        if schema not in provider.schemas:
            raise ProviderUnavailable(
                provider=provider.name,
                reason="schema_unsupported",
                alternatives=_configured_names(schema, exclude=provider.name),
                hint=f"'{provider.name}' does not serve schema '{schema.value}'.",
            )
        if not provider.is_configured():
            raise ProviderUnavailable(
                provider=provider.name,
                reason="not_configured",
                alternatives=_configured_names(schema, exclude=provider.name),
                hint=provider.hint(),
            )
        return provider

    candidates = [p for p in PROVIDERS.values() if schema in p.schemas and p.is_configured()]
    if req.granularity is not None:
        candidates = [p for p in candidates if req.granularity in p.capabilities().granularities]
    if not candidates:
        unconfigured = [p for p in PROVIDERS.values() if schema in p.schemas]
        raise ProviderUnavailable(
            provider="",
            reason="no_provider",
            alternatives=sorted(p.name for p in unconfigured),
            hint=" | ".join(f"{p.name}: {p.hint()}" for p in unconfigured),
        )
    return min(candidates, key=lambda p: p.priority)


def _is_yearly(schema: DataSchema, granularity: Granularity | None) -> bool:
    return schema == DataSchema.MACRO_SERIES or granularity == Granularity.ONE_DAY


def _partition_keys(yearly: bool, start: datetime, end: datetime) -> list[str]:
    if yearly:
        return [f"{y:04d}" for y in range(start.year, end.year + 1)]
    keys: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        keys.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return keys


def _partition_span(key: str, yearly: bool) -> tuple[datetime, datetime]:
    if yearly:
        year = int(key)
        return datetime(year, 1, 1, tzinfo=UTC), datetime(year + 1, 1, 1, tzinfo=UTC)
    year, month = (int(part) for part in key.split("-"))
    nxt_year, nxt_month = (year + 1, 1) if month == 12 else (year, month + 1)
    return datetime(year, month, 1, tzinfo=UTC), datetime(nxt_year, nxt_month, 1, tzinfo=UTC)


def _is_fresh(row: Dataset, partition_end: datetime, now: datetime, ttl: timedelta) -> bool:
    if partition_end <= now:
        return True  # partition lies strictly in the past → immutable
    return row.fetched_at >= now - ttl


async def _dataset_row(
    db: AsyncSession, provider: str, req: FetchRequest, granularity: Granularity | None, key: str
) -> Dataset | None:
    result = await db.execute(
        select(Dataset).where(
            Dataset.provider == provider,
            Dataset.symbol == req.symbol,
            Dataset.data_schema == req.schema_.value,
            Dataset.granularity == (granularity.value if granularity else None),
            Dataset.partition_key == key,
        )
    )
    return result.scalar_one_or_none()


async def fetch(db: AsyncSession, req: FetchRequest) -> pa.Table:
    """Fetch data for a request, serving cached parquet partitions where fresh."""
    now = datetime.now(UTC)
    end = min(req.end or now, now)
    req = req.model_copy(update={"symbol": req.symbol.upper(), "end": end})
    provider = _select_provider(req)

    if req.schema_ == DataSchema.FILINGS:
        return await provider.fetch(req)

    granularity = req.granularity or (
        Granularity.ONE_DAY if req.schema_ == DataSchema.OHLCV else None
    )
    yearly = _is_yearly(req.schema_, granularity)
    ttl = _YEARLY_TTL if yearly else _MONTHLY_TTL

    tables: list[pa.Table] = []
    for key in _partition_keys(yearly, req.start, end):
        p_start, p_end = _partition_span(key, yearly)
        row = await _dataset_row(db, provider.name, req, granularity, key)
        table: pa.Table | None = None
        if row is not None and _is_fresh(row, p_end, now, ttl):
            table = await cache.read_partition(
                provider.name, req.schema_, req.symbol, granularity, key
            )
        if table is None:
            sub = req.model_copy(
                update={"start": p_start, "end": min(p_end, now), "granularity": granularity}
            )
            table = await provider.fetch(sub)
            await cache.write_partition(
                db, provider.name, req.schema_, req.symbol, granularity, key, table
            )
        tables.append(table)

    if not tables:
        return ARROW_SCHEMAS[req.schema_].empty_table()
    combined = pa.concat_tables(tables).sort_by("ts")
    ts = combined.column("ts")
    mask = pc.and_(pc.greater_equal(ts, req.start), pc.less_equal(ts, end))
    return combined.filter(mask)


async def provider_status() -> list[dict]:
    """Status of every registered provider, sorted by routing preference."""
    return [
        {
            "name": p.name,
            "configured": p.is_configured(),
            "requires_paid_key": p.requires_paid_key,
            "schemas": sorted(s.value for s in p.schemas),
            "priority": p.priority,
            "hint": p.hint(),
        }
        for p in sorted(PROVIDERS.values(), key=lambda p: (p.priority, p.name))
    ]
