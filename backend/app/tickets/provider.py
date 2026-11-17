"""Ticket creation behind a TicketProvider interface: Postgres in v1; Zammad/GLPI/Jira adapters later."""
from __future__ import annotations

import logging
from typing import Protocol

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.db import Ticket, User

log = logging.getLogger("tickets")


class TicketProvider(Protocol):
    async def create(self, session: AsyncSession, user: User, *, subject: str, description: str,
                     category: str, priority: str, conversation_id: str | None) -> Ticket: ...


class PostgresTicketProvider:
    def __init__(self, settings: Settings):
        self.s = settings

    async def create(self, session, user, *, subject, description, category, priority, conversation_id):
        t = Ticket(user_id=user.id, conversation_id=conversation_id, subject=subject[:200],
                   description=description, category=category, priority=priority)
        session.add(t)
        await session.commit()
        await session.refresh(t)
        await self._notify(t, user)
        return t

    async def _notify(self, t: Ticket, user: User) -> None:
        """Best-effort Slack notification; failures never fail ticket creation."""
        if not self.s.slack_webhook_url:
            log.info("ticket %s created by %s (no Slack webhook configured)", t.ref, user.email)
            return
        try:
            async with httpx.AsyncClient(timeout=5) as c:
                await c.post(self.s.slack_webhook_url, json={
                    "text": f":ticket: *{t.ref}* [{t.priority}] {t.subject}\nFrom: {user.name} <{user.email}>"})
        except Exception as e:
            log.warning("slack notify failed: %s", e)


def get_ticket_provider(s: Settings) -> TicketProvider:
    if s.ticket_provider == "postgres":
        return PostgresTicketProvider(s)
    raise ValueError(f"unknown TICKET_PROVIDER {s.ticket_provider!r}")
