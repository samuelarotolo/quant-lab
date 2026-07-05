"""Pure partitioning rules for the parquet cache.

Kinds: yearly ("2024") for daily bars + macro series, monthly ("2024-06")
for intraday bars, daily ("2024-06-15") for trades / top-of-book — tick
volumes make anything coarser unwieldy. Past partitions are immutable; only
the partition containing "now" goes stale (per-kind TTL from settings).
"""

from datetime import UTC, datetime, timedelta

from app.data.schemas import DataSchema, Granularity

KIND_YEARLY = "yearly"
KIND_MONTHLY = "monthly"
KIND_DAILY = "daily"

TICK_SCHEMAS = frozenset({DataSchema.TRADES, DataSchema.BOOK_L1})


def partition_kind(schema: DataSchema, granularity: Granularity | None) -> str:
    if schema in TICK_SCHEMAS:
        return KIND_DAILY
    if schema == DataSchema.MACRO_SERIES or granularity == Granularity.ONE_DAY:
        return KIND_YEARLY
    return KIND_MONTHLY


def partition_keys(kind: str, start: datetime, end: datetime) -> list[str]:
    if kind == KIND_YEARLY:
        return [f"{y:04d}" for y in range(start.year, end.year + 1)]
    if kind == KIND_MONTHLY:
        keys: list[str] = []
        year, month = start.year, start.month
        while (year, month) <= (end.year, end.month):
            keys.append(f"{year:04d}-{month:02d}")
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        return keys
    keys = []
    day = start.date()
    last = end.date()
    while day <= last:
        keys.append(day.isoformat())
        day += timedelta(days=1)
    return keys


def partition_span(kind: str, key: str) -> tuple[datetime, datetime]:
    if kind == KIND_YEARLY:
        year = int(key)
        return datetime(year, 1, 1, tzinfo=UTC), datetime(year + 1, 1, 1, tzinfo=UTC)
    if kind == KIND_MONTHLY:
        year, month = (int(part) for part in key.split("-"))
        nxt_year, nxt_month = (year + 1, 1) if month == 12 else (year, month + 1)
        return datetime(year, month, 1, tzinfo=UTC), datetime(nxt_year, nxt_month, 1, tzinfo=UTC)
    day = datetime.fromisoformat(key).replace(tzinfo=UTC)
    return day, day + timedelta(days=1)
