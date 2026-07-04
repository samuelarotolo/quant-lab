"""Seed (or re-seed) the Pine example library.

Run inside the backend container: `python -m app.scripts.seed_pine_examples`
(or `make seed-pine` from the repo root). Idempotent: upserts by title and
re-embeds when VOYAGE_API_KEY is configured.
"""

import asyncio

from app.db.session import SessionLocal
from app.pine.examples import seed_from_file


async def main() -> None:
    async with SessionLocal() as db:
        result = await seed_from_file(db)
    print(
        f"pine examples seeded: {result['created']} created, "
        f"{result['updated']} updated ({result['mode']})"
    )


if __name__ == "__main__":
    asyncio.run(main())
