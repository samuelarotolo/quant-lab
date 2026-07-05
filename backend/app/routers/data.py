"""User-facing data endpoints: provider status, dataset catalog, previews."""

import tempfile
import uuid
from datetime import date, datetime

import anyio.to_thread
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import s3
from app.data import service
from app.db.models import Dataset
from app.db.session import get_db
from app.deps import require_auth

PREVIEW_MAX_ROWS = 200

router = APIRouter(prefix="/api/data", tags=["data"], dependencies=[Depends(require_auth)])


def _dataset_to_dict(d: Dataset) -> dict:
    return {
        "id": str(d.id),
        "provider": d.provider,
        "symbol": d.symbol,
        "schema": d.data_schema,
        "granularity": d.granularity,
        "partition_key": d.partition_key,
        "start_ts": d.start_ts.isoformat() if d.start_ts else None,
        "end_ts": d.end_ts.isoformat() if d.end_ts else None,
        "row_count": d.row_count,
        "s3_key": d.s3_key,
        "content_hash": d.content_hash,
        "fetched_at": d.fetched_at.isoformat(),
        "meta": d.meta,
    }


@router.get("/providers")
async def list_providers() -> list[dict]:
    return await service.provider_status()


@router.get("/catalog")
async def list_catalog(
    provider: str | None = Query(default=None),
    symbol: str | None = Query(default=None),
    schema: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    stmt = select(Dataset).order_by(Dataset.symbol, Dataset.partition_key)
    if provider:
        stmt = stmt.where(Dataset.provider == provider)
    if symbol:
        stmt = stmt.where(Dataset.symbol == symbol.upper())
    if schema:
        stmt = stmt.where(Dataset.data_schema == schema)
    rows = (await db.execute(stmt)).scalars().all()
    return [_dataset_to_dict(d) for d in rows]


async def _get_dataset(db: AsyncSession, dataset_id: uuid.UUID) -> Dataset:
    row = (
        await db.execute(select(Dataset).where(Dataset.id == dataset_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="dataset not found")
    return row


def _json_safe(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    return value


def _duckdb_preview(s3_key: str, limit: int) -> dict:
    """Runs in a worker thread: pull the parquet, let DuckDB slice it."""
    import duckdb

    raw = s3.get_bytes(s3_key)
    with tempfile.NamedTemporaryFile(suffix=".parquet") as tmp:
        tmp.write(raw)
        tmp.flush()
        con = duckdb.connect()
        try:
            rel = con.execute(
                "SELECT * FROM read_parquet(?) LIMIT ?", [tmp.name, limit]
            )
            columns = [d[0] for d in rel.description]
            rows = [[_json_safe(v) for v in row] for row in rel.fetchall()]
            total = con.execute(
                "SELECT count(*) FROM read_parquet(?)", [tmp.name]
            ).fetchone()[0]
        finally:
            con.close()
    return {"columns": columns, "rows": rows, "total_rows": total, "size_bytes": len(raw)}


@router.get("/catalog/{dataset_id}/preview")
async def preview_dataset(
    dataset_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=PREVIEW_MAX_ROWS),
    db: AsyncSession = Depends(get_db),
) -> dict:
    row = await _get_dataset(db, dataset_id)
    try:
        preview = await anyio.to_thread.run_sync(_duckdb_preview, row.s3_key, limit)
    except Exception as exc:  # noqa: BLE001 — missing/corrupt object surfaces as 502
        raise HTTPException(
            status_code=502, detail=f"failed to read cached parquet: {exc}"
        ) from exc
    return {"dataset": _dataset_to_dict(row), **preview}


@router.delete("/catalog/{dataset_id}")
async def evict_dataset(dataset_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> dict:
    """Evict one cached partition (row + parquet). The next fetch touching its
    range refetches from the provider — the manual staleness override."""
    row = await _get_dataset(db, dataset_id)
    await anyio.to_thread.run_sync(s3.delete_object, row.s3_key)
    await db.delete(row)
    await db.commit()
    return {"evicted": True, "partition_key": row.partition_key}
