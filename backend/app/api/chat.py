"""Chat (Server-Sent Events), conversations and message feedback."""
from __future__ import annotations

import json
import logging
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, get_agent, limiter
from app.core.config import Settings, get_settings
from app.core.db import get_session, maker
from app.models.db import Conversation, Feedback, Message, User

log = logging.getLogger("chat")
router = APIRouter(prefix="/api/v1", tags=["chat"])

# user-facing progress labels per graph node (frontend localizes by key)
STEP_LABELS = {"analyze": "analyzing", "kb_retrieve": "searching_kb", "grade_kb": "checking_kb",
               "web_search": "searching_web", "grade_web": "checking_web",
               "answer_kb": "writing", "answer_web": "writing"}


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(body: ChatIn, user: User = Depends(current_user), agent=Depends(get_agent),
               s: Settings = Depends(get_settings)):
    if not limiter.check(f"chat:{user.id}", s.chat_rate_per_minute):
        raise HTTPException(429, "Too many messages, please slow down")

    async with maker()() as db:
        if body.conversation_id:
            conv = await db.get(Conversation, body.conversation_id)
            if not conv or conv.user_id != user.id:
                raise HTTPException(404, "Conversation not found")
        else:
            conv = Conversation(user_id=user.id, title=body.message.strip()[:100])
            db.add(conv)
            await db.flush()
        rows = (await db.execute(select(Message).where(Message.conversation_id == conv.id)
                                 .order_by(Message.created_at.desc()).limit(8))).scalars().all()
        history = [{"role": m.role, "content": m.content} for m in reversed(rows)]
        db.add(Message(conversation_id=conv.id, role="user", content=body.message))
        await db.commit()
        conv_id = conv.id

    async def events():
        t0 = time.monotonic()
        yield sse("meta", {"conversation_id": conv_id})
        final: dict = {}
        async for node, upd in agent.stream(body.message, history):
            if node == "final":
                final = upd
            elif node in STEP_LABELS:
                yield sse("status", {"step": STEP_LABELS[node]})
        async with maker()() as db:
            msg = Message(conversation_id=conv_id, role="assistant", content=final.get("answer", ""),
                          source_type=final.get("source_type"), citations=final.get("citations", []),
                          suggest_ticket=bool(final.get("suggest_ticket")), lang=final.get("lang"),
                          trace=final.get("trace", []))
            db.add(msg)
            await db.commit()
            msg_id = msg.id
        log.info("chat user=%s route=%s ms=%d", user.id, final.get("source_type"), (time.monotonic() - t0) * 1000)
        yield sse("answer", {"message_id": msg_id, "content": msg.content, "source_type": msg.source_type,
                             "citations": msg.citations, "suggest_ticket": msg.suggest_ticket, "lang": msg.lang})
        yield sse("done", {})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/conversations")
async def list_conversations(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(Conversation).where(Conversation.user_id == user.id)
                                  .order_by(Conversation.created_at.desc()).limit(50))).scalars().all()
    return [{"id": c.id, "title": c.title, "created_at": c.created_at} for c in rows]


@router.get("/conversations/{conv_id}/messages")
async def conversation_messages(conv_id: str, user: User = Depends(current_user),
                                session: AsyncSession = Depends(get_session)):
    conv = await session.get(Conversation, conv_id)
    if not conv or conv.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    rows = (await session.execute(select(Message).where(Message.conversation_id == conv_id)
                                  .order_by(Message.created_at))).scalars().all()
    return [{"id": m.id, "role": m.role, "content": m.content, "source_type": m.source_type,
             "citations": m.citations, "suggest_ticket": m.suggest_ticket, "created_at": m.created_at}
            for m in rows]


class FeedbackIn(BaseModel):
    rating: int = Field(ge=-1, le=1)
    comment: str = Field(default="", max_length=1000)


@router.post("/messages/{message_id}/feedback", status_code=201)
async def feedback(message_id: str, body: FeedbackIn, user: User = Depends(current_user),
                   session: AsyncSession = Depends(get_session)):
    if body.rating == 0:
        raise HTTPException(422, "rating must be 1 or -1")
    msg = await session.get(Message, message_id)
    conv = await session.get(Conversation, msg.conversation_id) if msg else None
    if not msg or msg.role != "assistant" or conv.user_id != user.id:
        raise HTTPException(404, "Message not found")
    session.add(Feedback(message_id=message_id, user_id=user.id, rating=body.rating, comment=body.comment))
    await session.commit()
    return {"ok": True}
