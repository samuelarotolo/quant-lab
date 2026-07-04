import asyncio
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import loop
from app.config import settings
from app.db.models import AgentMessage, AgentSession
from app.db.session import get_db
from app.deps import require_auth
from app.events.bus import bus, replay_session_events, sse_format

router = APIRouter(tags=["agent"], dependencies=[Depends(require_auth)])

KEEPALIVE_S = 15


class SessionCreate(BaseModel):
    title: str | None = None


class UserMessage(BaseModel):
    text: str


def session_dict(s: AgentSession) -> dict:
    return {
        "id": str(s.id),
        "project_id": str(s.project_id),
        "title": s.title,
        "model": s.model,
        "status": s.status,
        "created_at": s.created_at.isoformat(),
    }


@router.get("/api/projects/{project_id}/agent/sessions")
async def list_sessions(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = (
        await db.execute(
            select(AgentSession)
            .where(AgentSession.project_id == project_id)
            .order_by(AgentSession.created_at.desc())
        )
    ).scalars().all()
    return [session_dict(s) for s in rows]


@router.post("/api/projects/{project_id}/agent/sessions", status_code=201)
async def create_session(
    project_id: uuid.UUID, body: SessionCreate, db: AsyncSession = Depends(get_db)
) -> dict:
    session = AgentSession(
        project_id=project_id, title=body.title or "New session", model=settings.agent_model
    )
    db.add(session)
    await db.commit()
    return session_dict(session)


async def _get_session(db: AsyncSession, session_id: uuid.UUID) -> AgentSession:
    session = (
        await db.execute(select(AgentSession).where(AgentSession.id == session_id))
    ).scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=404, detail="session not found")
    return session


@router.get("/api/agent/sessions/{session_id}/messages")
async def list_messages(session_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[dict]:
    await _get_session(db, session_id)
    rows = (
        await db.execute(
            select(AgentMessage)
            .where(AgentMessage.session_id == session_id)
            .order_by(AgentMessage.seq)
        )
    ).scalars().all()
    return [
        {
            "id": str(m.id),
            "seq": m.seq,
            "role": m.role,
            "content": m.content,
            "token_usage": m.token_usage,
            "created_at": m.created_at.isoformat(),
        }
        for m in rows
    ]


@router.post("/api/agent/sessions/{session_id}/messages", status_code=202)
async def send_message(
    session_id: uuid.UUID, body: UserMessage, db: AsyncSession = Depends(get_db)
) -> dict:
    session = await _get_session(db, session_id)
    if loop.turn_running(session_id):
        raise HTTPException(status_code=409, detail="a turn is already running")
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="empty message")

    await loop.persist_message(
        session_id, "user", [{"type": "text", "text": body.text}]
    )
    loop.start_turn(session_id, session.project_id)
    return {"ok": True}


@router.post("/api/agent/sessions/{session_id}/cancel")
async def cancel(session_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> dict:
    await _get_session(db, session_id)
    await loop.cancel_turn(session_id)
    return {"ok": True}


@router.get("/api/agent/sessions/{session_id}/events")
async def session_events(
    session_id: uuid.UUID,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    db: AsyncSession = Depends(get_db),
):
    await _get_session(db, session_id)
    channel = f"session:{session_id}"

    async def stream():
        # Subscribe FIRST so nothing published during replay is lost; dedupe by seq.
        q = bus.subscribe(channel)
        try:
            sent_seq = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0
            for event in await replay_session_events(session_id, sent_seq):
                sent_seq = max(sent_seq, event["seq"])
                yield sse_format(event)
            while True:
                if await request.is_disconnected():
                    return
                try:
                    event = await asyncio.wait_for(q.get(), timeout=KEEPALIVE_S)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if event["seq"] <= sent_seq:
                    continue
                sent_seq = event["seq"]
                yield sse_format(event)
        finally:
            bus.unsubscribe(channel, q)

    return StreamingResponse(stream(), media_type="text/event-stream")
