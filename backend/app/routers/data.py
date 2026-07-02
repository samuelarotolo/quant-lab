"""User-facing data endpoints: provider status and cached-dataset catalog."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data import service
from app.db.models import Dataset
from app.db.session import get_db
from app.deps import require_auth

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
