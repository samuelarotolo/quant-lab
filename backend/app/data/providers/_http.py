"""Shared HTTP retry for providers: exponential backoff on 429/5xx."""

import asyncio

import httpx

MAX_RETRIES = 5
MAX_WAIT_S = 30.0


async def get_with_retry(client: httpx.AsyncClient, url: str, params: dict) -> httpx.Response:
    """GET with exponential backoff on 429/5xx (Retry-After respected).
    Raises httpx.HTTPStatusError once retries are exhausted."""
    delay = 1.0
    for attempt in range(MAX_RETRIES):
        resp = await client.get(url, params=params)
        if resp.status_code == 429 or resp.status_code >= 500:
            if attempt == MAX_RETRIES - 1:
                resp.raise_for_status()
            retry_after = resp.headers.get("Retry-After")
            wait = float(retry_after) if retry_after and retry_after.isdigit() else delay
            await asyncio.sleep(min(wait, MAX_WAIT_S))
            delay *= 2
            continue
        resp.raise_for_status()
        return resp
    raise httpx.HTTPError("retries exhausted")  # unreachable
