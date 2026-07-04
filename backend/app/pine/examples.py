"""Pine example library: Voyage embeddings + semantic search with a
Postgres full-text fallback when no embedding key is configured."""

import json
import logging
import re
from pathlib import Path

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import PineExample

logger = logging.getLogger(__name__)

VOYAGE_URL = "https://api.voyageai.com/v1/embeddings"
SEED_PATH = Path(__file__).parent / "seed_examples.json"
EMBED_BATCH = 32


class EmbeddingUnavailable(Exception):
    """No Voyage key configured (or the call failed) — caller should fall back."""


async def embed_texts(texts: list[str], input_type: str) -> list[list[float]]:
    """Embed texts via Voyage. input_type: 'document' for corpus rows,
    'query' for search queries (asymmetric embedding)."""
    if not settings.voyage_api_key:
        raise EmbeddingUnavailable("VOYAGE_API_KEY not set")
    out: list[list[float]] = []
    async with httpx.AsyncClient(timeout=30) as client:
        for i in range(0, len(texts), EMBED_BATCH):
            batch = texts[i : i + EMBED_BATCH]
            resp = await client.post(
                VOYAGE_URL,
                headers={"Authorization": f"Bearer {settings.voyage_api_key}"},
                json={
                    "model": settings.voyage_model,
                    "input": batch,
                    "input_type": input_type,
                    "output_dimension": settings.embedding_dims,
                },
            )
            if resp.status_code != 200:
                raise EmbeddingUnavailable(f"Voyage API {resp.status_code}: {resp.text[:200]}")
            data = sorted(resp.json()["data"], key=lambda d: d["index"])
            out.extend(d["embedding"] for d in data)
    return out


def _embedding_text(title: str, description: str, tags: list, body: str) -> str:
    return f"{title}\n{description}\ntags: {', '.join(tags)}\n\n{body}"


async def search_examples(
    db: AsyncSession, query: str, limit: int = 3
) -> tuple[list[PineExample], str]:
    """Returns (matches, mode) where mode ∈ 'embedding' | 'fulltext' | 'ilike'."""
    if settings.voyage_api_key:
        try:
            [query_vec] = await embed_texts([query], input_type="query")
            rows = (
                await db.execute(
                    select(PineExample)
                    .where(PineExample.embedding.is_not(None))
                    .order_by(PineExample.embedding.cosine_distance(query_vec))
                    .limit(limit)
                )
            ).scalars().all()
            if rows:
                return list(rows), "embedding"
        except EmbeddingUnavailable as exc:
            logger.warning("embedding search unavailable, falling back to FTS: %s", exc)

    # websearch_to_tsquery ANDs terms — try that first (precise), then an OR
    # form ranked by ts_rank so long natural-language queries still match.
    or_query = " OR ".join(re.findall(r"[a-zA-Z0-9_.]+", query)) or query
    for candidate in (query, or_query):
        ts_query = func.websearch_to_tsquery("english", candidate)
        rows = (
            await db.execute(
                select(PineExample)
                .where(PineExample.fts.op("@@")(ts_query))
                .order_by(func.ts_rank(PineExample.fts, ts_query).desc())
                .limit(limit)
            )
        ).scalars().all()
        if rows:
            return list(rows), "fulltext"

    # Last resort: substring match on title/description for single rare terms.
    pattern = f"%{query.strip()[:80]}%"
    rows = (
        await db.execute(
            select(PineExample)
            .where(PineExample.title.ilike(pattern) | PineExample.description.ilike(pattern))
            .limit(limit)
        )
    ).scalars().all()
    return list(rows), "ilike"


async def seed_from_file(db: AsyncSession, path: Path = SEED_PATH) -> dict:
    """Upsert examples by title; (re)embed everything when a key is present."""
    examples = json.loads(path.read_text())

    embeddings: list[list[float] | None] = [None] * len(examples)
    mode = "no-embeddings (FTS fallback active)"
    if settings.voyage_api_key:
        texts = [
            _embedding_text(e["title"], e.get("description", ""), e.get("tags", []), e["body"])
            for e in examples
        ]
        embeddings = list(await embed_texts(texts, input_type="document"))
        mode = f"embedded via {settings.voyage_model}"

    existing = {
        row.title: row
        for row in (await db.execute(select(PineExample))).scalars().all()
    }
    created = updated = 0
    for example, embedding in zip(examples, embeddings, strict=True):
        row = existing.get(example["title"])
        if row is None:
            db.add(
                PineExample(
                    title=example["title"],
                    tags=example.get("tags", []),
                    description=example.get("description", ""),
                    body=example["body"],
                    embedding=embedding,
                )
            )
            created += 1
        else:
            row.tags = example.get("tags", [])
            row.description = example.get("description", "")
            row.body = example["body"]
            if embedding is not None:
                row.embedding = embedding
            updated += 1
    await db.commit()
    return {"created": created, "updated": updated, "mode": mode}
