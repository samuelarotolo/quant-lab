"""Copilot: trade-log upload, column mapping, and analysis runs.

Analyses execute `python -m quantlab.copilot` inside the sandbox (first-party
code, Phase 1 machinery) against a hidden system project's workspace; the
resulting report.json is stored on the analysis row for the report UI."""

import asyncio
import uuid
from io import BytesIO

import anyio.to_thread
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import s3
from app.db.models import Analysis, Project, TradeLog, utcnow
from app.db.session import SessionLocal, get_db
from app.deps import require_auth
from app.sandbox import runner
from app.vfs import store

router = APIRouter(prefix="/api/copilot", tags=["copilot"], dependencies=[Depends(require_auth)])

COPILOT_SLUG = "__copilot__"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
SAMPLE_ROWS = 5
ANALYSIS_TIMEOUT_S = 600

# target field -> substrings for column-name suggestions (checked lowercase)
MAPPING_HINTS: dict[str, list[str]] = {
    "pnl": ["pnl", "p&l", "p/l", "profit", "net", "realized"],
    "ts": ["entry time", "open time", "opened", "entry", "open date", "time", "date"],
    "exit_ts": ["exit time", "close time", "closed", "exit", "close date"],
    "symbol": ["symbol", "ticker", "instrument", "market"],
    "side": ["side", "direction", "type"],
    "size": ["size", "qty", "quantity", "contracts", "shares", "volume"],
    "fees": ["fee", "commission"],
}
REQUIRED_FIELDS = ("pnl", "ts")
OPTIONAL_FIELDS = ("exit_ts", "symbol", "side", "size", "fees")


class MappingBody(BaseModel):
    mapping: dict[str, str]


class AnalysisCreate(BaseModel):
    seed: int = 42
    n_sims: int = Field(default=5000, ge=100, le=50_000)
    regime_symbol: str = "SPY"
    ruleset: dict = Field(default_factory=dict)


def _suggest_mapping(columns: list[str]) -> dict[str, str]:
    suggestion: dict[str, str] = {}
    used: set[str] = set()
    for field, hints in MAPPING_HINTS.items():
        for hint in hints:
            match = next((c for c in columns if c not in used and hint in c.lower()), None)
            if match:
                suggestion[field] = match
                used.add(match)
                break
    return suggestion


def _log_dict(log: TradeLog) -> dict:
    return {
        "id": str(log.id),
        "name": log.name,
        "original_filename": log.original_filename,
        "column_mapping": log.column_mapping,
        "row_count": log.row_count,
        "is_mapped": log.s3_key is not None,
        "meta": log.meta,
        "created_at": log.created_at.isoformat(),
    }


def _analysis_dict(a: Analysis, include_result: bool = False) -> dict:
    out = {
        "id": str(a.id),
        "trade_log_id": str(a.trade_log_id),
        "params": a.params,
        "seed": a.seed,
        "status": a.status,
        "error": a.error,
        "created_at": a.created_at.isoformat(),
        "finished_at": a.finished_at.isoformat() if a.finished_at else None,
    }
    if include_result:
        out["result"] = a.result
    return out


async def _get_log(db: AsyncSession, log_id: uuid.UUID) -> TradeLog:
    log = (await db.execute(select(TradeLog).where(TradeLog.id == log_id))).scalar_one_or_none()
    if log is None:
        raise HTTPException(status_code=404, detail="trade log not found")
    return log


async def _copilot_project_id(db: AsyncSession) -> uuid.UUID:
    project = (
        await db.execute(select(Project).where(Project.slug == COPILOT_SLUG))
    ).scalar_one_or_none()
    if project is None:
        project = Project(name="Copilot (system)", slug=COPILOT_SLUG, settings={"system": True})
        db.add(project)
        await db.commit()
    return project.id


async def _blob_key(db: AsyncSession, sha: str) -> str:
    from app.db.models import Blob

    blob = (await db.execute(select(Blob).where(Blob.sha256 == sha))).scalar_one()
    return blob.s3_key


@router.get("/trade-logs")
async def list_trade_logs(db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = (
        await db.execute(select(TradeLog).order_by(TradeLog.created_at.desc()))
    ).scalars().all()
    return [_log_dict(r) for r in rows]


@router.post("/trade-logs", status_code=201)
async def upload_trade_log(file: UploadFile, db: AsyncSession = Depends(get_db)) -> dict:
    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="CSV exceeds 20MB")
    try:
        df = await anyio.to_thread.run_sync(lambda: pd.read_csv(BytesIO(raw)))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"could not parse CSV: {exc}") from exc
    if df.empty:
        raise HTTPException(status_code=400, detail="CSV has no rows")

    blob_sha = await store.put_blob(db, raw)
    filename = file.filename or "trades.csv"
    log = TradeLog(
        name=filename.rsplit(".", 1)[0],
        original_filename=filename,
        raw_blob_sha=blob_sha,
        meta={"raw_rows": int(df.shape[0]), "raw_columns": list(df.columns)},
    )
    db.add(log)
    await db.commit()

    sample = df.head(SAMPLE_ROWS).astype(str).to_dict(orient="records")
    return {
        **_log_dict(log),
        "columns": list(df.columns),
        "sample": sample,
        "suggested_mapping": _suggest_mapping(list(df.columns)),
    }


@router.put("/trade-logs/{log_id}/mapping")
async def set_mapping(
    log_id: uuid.UUID, body: MappingBody, db: AsyncSession = Depends(get_db)
) -> dict:
    log = await _get_log(db, log_id)
    mapping = body.mapping
    for field in REQUIRED_FIELDS:
        if not mapping.get(field):
            raise HTTPException(status_code=400, detail=f"mapping must include '{field}'")

    raw = await anyio.to_thread.run_sync(s3.get_bytes, await _blob_key(db, log.raw_blob_sha))
    df = await anyio.to_thread.run_sync(lambda: pd.read_csv(BytesIO(raw)))
    missing = [c for c in mapping.values() if c and c not in df.columns]
    if missing:
        raise HTTPException(status_code=400, detail=f"columns not in CSV: {missing}")

    out = pd.DataFrame()
    out["ts"] = pd.to_datetime(df[mapping["ts"]], utc=True, errors="coerce", format="mixed")
    pnl_raw = (
        df[mapping["pnl"]]
        .astype(str)
        .str.strip()
        # accounting-style negatives: "($123.45)" → "-123.45"
        .str.replace(r"^\((.*)\)$", r"-\1", regex=True)
        .str.replace(r"[$,\s]", "", regex=True)
    )
    out["pnl"] = pd.to_numeric(pnl_raw, errors="coerce")
    for field in OPTIONAL_FIELDS:
        column = mapping.get(field)
        if not column:
            continue
        if field == "exit_ts":
            out[field] = pd.to_datetime(df[column], utc=True, errors="coerce", format="mixed")
        elif field in ("size", "fees"):
            out[field] = pd.to_numeric(df[column], errors="coerce")
        else:
            out[field] = df[column].astype(str)

    before = len(out)
    out = out.dropna(subset=["ts", "pnl"]).sort_values("ts").reset_index(drop=True)
    if out.empty:
        raise HTTPException(
            status_code=400,
            detail="no valid rows after mapping — check the ts/pnl column choices",
        )

    key = f"copilot/{log.id}/trades.parquet"

    def _write() -> None:
        buf = BytesIO()
        out.to_parquet(buf, index=False)
        s3.put_bytes(key, buf.getvalue())

    await anyio.to_thread.run_sync(_write)
    log.column_mapping = mapping
    log.row_count = int(len(out))
    log.s3_key = key
    log.meta = {**log.meta, "dropped_rows": int(before - len(out))}
    await db.commit()
    return _log_dict(log)


@router.get("/trade-logs/{log_id}/analyses")
async def list_analyses(log_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[dict]:
    await _get_log(db, log_id)
    rows = (
        await db.execute(
            select(Analysis)
            .where(Analysis.trade_log_id == log_id)
            .order_by(Analysis.created_at.desc())
        )
    ).scalars().all()
    return [_analysis_dict(a) for a in rows]


@router.post("/trade-logs/{log_id}/analyses", status_code=202)
async def create_analysis(
    log_id: uuid.UUID, body: AnalysisCreate, db: AsyncSession = Depends(get_db)
) -> dict:
    log = await _get_log(db, log_id)
    if log.s3_key is None:
        raise HTTPException(status_code=400, detail="set a column mapping first")
    analysis = Analysis(
        trade_log_id=log.id,
        seed=body.seed,
        params={
            "n_sims": body.n_sims,
            "regime_symbol": body.regime_symbol,
            "ruleset": body.ruleset,
        },
    )
    db.add(analysis)
    await db.commit()
    asyncio.create_task(_run_analysis(analysis.id))
    return _analysis_dict(analysis)


@router.get("/analyses/{analysis_id}")
async def get_analysis(analysis_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> dict:
    analysis = (
        await db.execute(select(Analysis).where(Analysis.id == analysis_id))
    ).scalar_one_or_none()
    if analysis is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    return _analysis_dict(analysis, include_result=True)


async def _run_analysis(analysis_id: uuid.UUID) -> None:
    import json

    async with SessionLocal() as db:
        analysis = (
            await db.execute(select(Analysis).where(Analysis.id == analysis_id))
        ).scalar_one()
        log = await _get_log(db, analysis.trade_log_id)
        analysis.status = "running"
        await db.commit()
        project_id = await _copilot_project_id(db)
        seed, params = analysis.seed, analysis.params
        trades_key = log.s3_key

    base = f"analyses/{analysis_id}"
    try:
        trades_bytes = await anyio.to_thread.run_sync(s3.get_bytes, trades_key)
        run_params = {
            "trades_path": f"{base}/trades.parquet",
            "out_path": f"{base}/report.json",
            "seed": seed,
            **params,
        }
        async with SessionLocal() as db:
            await store.write_file(
                db, project_id, f"{base}/trades.parquet", trades_bytes, created_by="user"
            )
            await store.write_file(
                db,
                project_id,
                f"{base}/params.json",
                json.dumps(run_params).encode(),
                created_by="user",
            )
            await db.commit()

        result = await runner.execute(
            project_id=project_id,
            kind="python",
            command=f"-m quantlab.copilot {base}/params.json",
            timeout_s=ANALYSIS_TIMEOUT_S,
        )
        if result["status"] != "succeeded":
            raise RuntimeError(
                f"analysis run {result['status']} (exit {result['exit_code']}): "
                f"{result['stderr_tail'][-1500:]}"
            )

        async with SessionLocal() as db:
            _head, content = await store.read_file(db, project_id, f"{base}/report.json")
            report = json.loads(content.decode())
            analysis = (
                await db.execute(select(Analysis).where(Analysis.id == analysis_id))
            ).scalar_one()
            analysis.result = report
            analysis.execution_run_id = uuid.UUID(result["run_id"])
            analysis.status = "succeeded"
            analysis.finished_at = utcnow()
            await db.commit()
    except Exception as exc:  # noqa: BLE001 — persist the failure for the UI
        async with SessionLocal() as db:
            analysis = (
                await db.execute(select(Analysis).where(Analysis.id == analysis_id))
            ).scalar_one()
            analysis.status = "failed"
            analysis.error = str(exc)[:2000]
            analysis.finished_at = utcnow()
            await db.commit()
