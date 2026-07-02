"""Parquet partition cache: bytes in S3/MinIO, catalog rows in the datasets table."""

import hashlib
from datetime import datetime
from io import BytesIO

import anyio.to_thread
import pyarrow as pa
import pyarrow.parquet as pq
from botocore.exceptions import ClientError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.schemas import DataSchema, Granularity
from app.db.models import Dataset, utcnow
from app.s3 import get_bytes, put_bytes


def key_for(
    provider: str,
    schema: DataSchema,
    symbol: str,
    granularity: Granularity | None,
    partition: str,
) -> str:
    gran = granularity.value if granularity is not None else "none"
    return f"datasets/{provider}/{schema.value}/{symbol}/{gran}/{partition}.parquet"


def _read_parquet_from_s3(key: str) -> pa.Table | None:
    try:
        raw = get_bytes(key)
    except ClientError:
        return None
    return pq.read_table(BytesIO(raw))


def _serialize_and_put(key: str, table: pa.Table) -> tuple[str, int]:
    """Serialize table → parquet, upload, return (sha256, byte size)."""
    sink = BytesIO()
    pq.write_table(table, sink, compression="zstd")
    raw = sink.getvalue()
    put_bytes(key, raw)
    return hashlib.sha256(raw).hexdigest(), len(raw)


def _ts_bounds(table: pa.Table) -> tuple[datetime | None, datetime | None]:
    if table.num_rows == 0 or "ts" not in table.column_names:
        return None, None
    ts = table.column("ts")
    return ts[0].as_py(), ts[-1].as_py()  # table is sorted ascending by ts


async def read_partition(
    provider: str,
    schema: DataSchema,
    symbol: str,
    granularity: Granularity | None,
    partition: str,
) -> pa.Table | None:
    key = key_for(provider, schema, symbol, granularity, partition)
    return await anyio.to_thread.run_sync(_read_parquet_from_s3, key)


async def write_partition(
    db: AsyncSession,
    provider: str,
    schema: DataSchema,
    symbol: str,
    granularity: Granularity | None,
    partition_key: str,
    table: pa.Table,
) -> Dataset:
    """Upload the parquet bytes and upsert the matching Dataset catalog row."""
    key = key_for(provider, schema, symbol, granularity, partition_key)
    content_hash, _size = await anyio.to_thread.run_sync(_serialize_and_put, key, table)
    start_ts, end_ts = _ts_bounds(table)

    result = await db.execute(
        select(Dataset).where(
            Dataset.provider == provider,
            Dataset.symbol == symbol,
            Dataset.data_schema == schema.value,
            Dataset.granularity == (granularity.value if granularity else None),
            Dataset.partition_key == partition_key,
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        row = Dataset(
            provider=provider,
            symbol=symbol,
            data_schema=schema.value,
            granularity=granularity.value if granularity else None,
            partition_key=partition_key,
            s3_key=key,
        )
        db.add(row)
    row.start_ts = start_ts
    row.end_ts = end_ts
    row.row_count = table.num_rows
    row.content_hash = content_hash
    row.fetched_at = utcnow()
    await db.commit()
    return row
