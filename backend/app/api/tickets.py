"""Ticket endpoints: draft prefilled from a conversation, create, list, admin status updates."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import admin_user, current_user
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.models.db import Conversation, Message, Ticket, User
from app.tickets.provider import get_ticket_provider

router = APIRouter(prefix="/api/v1/tickets", tags=["tickets"])
CATEGORIES = ("laptop", "vpn", "sso_mfa", "gcp", "github", "docker", "access_request", "security", "other")


class TicketIn(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=8000)
    category: str = "other"
    priority: str = Field(default="normal", pattern="^(low|normal|high|urgent)$")
    conversation_id: str | None = None


class TicketOut(BaseModel):
    id: int
    ref: str
    subject: str
    description: str
    category: str
    priority: str
    status: str
    conversation_id: str | None
    created_at: datetime


def _out(t: Ticket) -> TicketOut:
    return TicketOut(id=t.id, ref=t.ref, subject=t.subject, description=t.description, category=t.category,
                     priority=t.priority, status=t.status, conversation_id=t.conversation_id,
                     created_at=t.created_at)


@router.get("/draft")
async def draft(conversation_id: str, user: User = Depends(current_user),
                session: AsyncSession = Depends(get_session)):
    """Prefill the ticket form from the conversation (what the escalation message promises)."""
    conv = await session.get(Conversation, conversation_id)
    if not conv or conv.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    msgs = (await session.execute(select(Message).where(Message.conversation_id == conversation_id)
                                  .order_by(Message.created_at))).scalars().all()
    first_user = next((m.content for m in msgs if m.role == "user"), "")
    transcript = "\n\n".join(f"{'Employee' if m.role == 'user' else 'Assistant'}: {m.content}" for m in msgs)
    return {"subject": first_user.strip().splitlines()[0][:120] if first_user else "",
            "description": f"Conversation with the support assistant:\n\n{transcript}"[:8000],
            "category": "other", "priority": "normal", "conversation_id": conversation_id}


@router.post("", response_model=TicketOut, status_code=201)
async def create_ticket(body: TicketIn, user: User = Depends(current_user),
                        session: AsyncSession = Depends(get_session), s: Settings = Depends(get_settings)):
    if body.category not in CATEGORIES:
        raise HTTPException(422, f"category must be one of {CATEGORIES}")
    if body.conversation_id:
        conv = await session.get(Conversation, body.conversation_id)
        if not conv or conv.user_id != user.id:
            raise HTTPException(404, "Conversation not found")
    t = await get_ticket_provider(s).create(
        session, user, subject=body.subject, description=body.description, category=body.category,
        priority=body.priority, conversation_id=body.conversation_id)
    return _out(t)


@router.get("", response_model=list[TicketOut])
async def list_tickets(all: bool = False, user: User = Depends(current_user),
                       session: AsyncSession = Depends(get_session)):
    q = select(Ticket).order_by(Ticket.created_at.desc()).limit(200)
    if not (all and user.role == "it_admin"):
        q = q.where(Ticket.user_id == user.id)
    return [_out(t) for t in (await session.execute(q)).scalars().all()]


class StatusIn(BaseModel):
    status: str = Field(pattern="^(open|in_progress|resolved|closed)$")


@router.patch("/{ticket_id}", response_model=TicketOut)
async def update_status(ticket_id: int, body: StatusIn, _: User = Depends(admin_user),
                        session: AsyncSession = Depends(get_session)):
    t = await session.get(Ticket, ticket_id)
    if not t:
        raise HTTPException(404, "Ticket not found")
    t.status = body.status
    await session.commit()
    return _out(t)
