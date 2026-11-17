"""Shared FastAPI dependencies: settings, DB session, current user, rate limit."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.service import decode_token
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.models.db import User

_bearer = HTTPBearer(auto_error=False)


async def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
                       session: AsyncSession = Depends(get_session),
                       s: Settings = Depends(get_settings)) -> User:
    uid = decode_token(creds.credentials, s) if creds else None
    user = await session.get(User, uid) if uid else None
    if not user:
        raise HTTPException(401, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    return user


async def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "it_admin":
        raise HTTPException(403, "IT admin only")
    return user


class RateLimiter:
    """Sliding-window limiter, in-memory (single API instance). Swap for Redis when scaling out."""

    def __init__(self) -> None:
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window: float = 60.0) -> bool:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


limiter = RateLimiter()


def get_agent(request: Request):
    return request.app.state.agent
