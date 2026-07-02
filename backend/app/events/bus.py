"""In-process event bus with optional DB persistence for SSE replay.

Channels are plain strings: agent sessions use f"session:{session_id}" (events
persisted to agent_events, replayable via Last-Event-ID), manual runs use
f"run:{run_id}" (live-only)."""

import asyncio
import json
from collections import defaultdict

from sqlalchemy import func, select

from app.db.models import AgentEvent
from app.db.session import SessionLocal


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._seq: dict[str, int] = {}
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def subscribe(self, channel: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=2000)
        self._subs[channel].add(q)
        return q

    def unsubscribe(self, channel: str, q: asyncio.Queue) -> None:
        self._subs[channel].discard(q)
        if not self._subs[channel]:
            self._subs.pop(channel, None)

    async def publish(
        self, channel: str, type_: str, payload: dict, session_id=None
    ) -> int:
        """Publish an event. If session_id is given the event is persisted to
        agent_events (its own short transaction) so reconnects can replay."""
        async with self._locks[channel]:
            seq = self._seq.get(channel)
            if seq is None and session_id is not None:
                async with SessionLocal() as db:
                    seq = (
                        await db.execute(
                            select(func.max(AgentEvent.seq)).where(
                                AgentEvent.session_id == session_id
                            )
                        )
                    ).scalar() or 0
            seq = (seq or 0) + 1
            self._seq[channel] = seq
            if session_id is not None:
                async with SessionLocal() as db:
                    db.add(
                        AgentEvent(session_id=session_id, seq=seq, type=type_, payload=payload)
                    )
                    await db.commit()

        event = {"seq": seq, "type": type_, "payload": payload}
        for q in list(self._subs.get(channel, ())):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass  # slow consumer; replay covers persisted channels
        return seq


bus = EventBus()


def sse_format(event: dict) -> str:
    return (
        f"id: {event['seq']}\n"
        f"event: {event['type']}\n"
        f"data: {json.dumps(event['payload'])}\n\n"
    )


async def replay_session_events(session_id, after_seq: int) -> list[dict]:
    async with SessionLocal() as db:
        rows = (
            await db.execute(
                select(AgentEvent)
                .where(AgentEvent.session_id == session_id, AgentEvent.seq > after_seq)
                .order_by(AgentEvent.seq)
            )
        ).scalars().all()
    return [{"seq": r.seq, "type": r.type, "payload": r.payload} for r in rows]
