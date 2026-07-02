"""SEC EDGAR filings provider (free, no key; polite User-Agent + throttling required).

FILINGS bypass the parquet partition cache — every call fetches live from EDGAR.
"""

import asyncio
import time
from datetime import UTC, datetime

import httpx
import pyarrow as pa

from app.config import settings
from app.data.providers.base import FILINGS_ARROW_SCHEMA, MarketDataProvider, ProviderUnavailable
from app.data.schemas import Capabilities, DataSchema, FetchRequest

_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
_ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{doc}"
_TIMEOUT_S = 30.0
_MIN_REQUEST_INTERVAL_S = 0.15  # stay well under SEC's 10 req/s fair-access limit

_ticker_to_cik: dict[str, int] = {}  # module-level cache, populated on first use
_throttle_lock = asyncio.Lock()
_last_request_at = 0.0


async def _polite_get(client: httpx.AsyncClient, url: str) -> httpx.Response:
    global _last_request_at
    async with _throttle_lock:
        wait = _MIN_REQUEST_INTERVAL_S - (time.monotonic() - _last_request_at)
        if wait > 0:
            await asyncio.sleep(wait)
        _last_request_at = time.monotonic()
    resp = await client.get(url)
    resp.raise_for_status()
    return resp


async def _resolve_cik(client: httpx.AsyncClient, ticker: str) -> int | None:
    if not _ticker_to_cik:
        resp = await _polite_get(client, _TICKERS_URL)
        for entry in resp.json().values():
            _ticker_to_cik[str(entry["ticker"]).upper()] = int(entry["cik_str"])
    return _ticker_to_cik.get(ticker.upper())


def _to_table(cik: int, recent: dict, req: FetchRequest) -> pa.Table:
    form_filter = str(req.params.get("form", "")).upper() or None
    end = req.end
    assert end is not None
    rows: list[dict] = []
    accessions = recent.get("accessionNumber", [])
    for i, accession in enumerate(accessions):
        form = recent["form"][i]
        if form_filter and form.upper() != form_filter:
            continue
        filed_at = datetime.strptime(recent["filingDate"][i], "%Y-%m-%d").replace(tzinfo=UTC)
        if filed_at < req.start or filed_at > end:
            continue
        doc = recent["primaryDocument"][i] or ""
        title = recent.get("primaryDocDescription", [""] * len(accessions))[i] or form
        url = _ARCHIVE_URL.format(cik=cik, accession=accession.replace("-", ""), doc=doc)
        rows.append(
            {"accession": accession, "form": form, "filed_at": filed_at, "title": title, "url": url}
        )
    if not rows:
        return FILINGS_ARROW_SCHEMA.empty_table()
    return pa.Table.from_pylist(rows, schema=FILINGS_ARROW_SCHEMA)


class EdgarProvider(MarketDataProvider):
    name = "edgar"
    schemas = frozenset({DataSchema.FILINGS})
    requires_paid_key = False
    priority = 50

    def is_configured(self) -> bool:
        return True

    def capabilities(self) -> Capabilities:
        return Capabilities(granularities=[], asset_classes=["equity"], max_lookback_days=None)

    def hint(self) -> str:
        return (
            "No key needed. Set EDGAR_USER_AGENT in .env to a descriptive contact string "
            "per SEC fair-access policy."
        )

    async def fetch(self, req: FetchRequest) -> pa.Table:
        headers = {"User-Agent": settings.edgar_user_agent}
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT_S, headers=headers) as client:
                cik = await _resolve_cik(client, req.symbol)
                if cik is None:
                    raise ProviderUnavailable(
                        provider=self.name,
                        reason="unknown_symbol",
                        hint=f"Ticker '{req.symbol}' not found in SEC company_tickers.json.",
                    )
                resp = await _polite_get(client, _SUBMISSIONS_URL.format(cik=cik))
                recent = resp.json().get("filings", {}).get("recent", {})
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                provider=self.name, reason="fetch_failed", hint=str(exc)
            ) from exc
        return _to_table(cik, recent, req)
