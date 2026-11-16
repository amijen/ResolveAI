"""Local email+password auth behind an AuthProvider interface (an Okta/OIDC provider can replace it later)."""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Protocol

import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.db import User


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${h.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        calc = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
        return hmac.compare_digest(calc.hex(), h)
    except Exception:
        return False


def make_token(user: User, s: Settings) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": user.id, "role": user.role, "iat": now, "exp": now + timedelta(minutes=s.access_token_minutes)}
    return jwt.encode(payload, s.secret_key, algorithm="HS256")


def decode_token(token: str, s: Settings) -> str | None:
    try:
        return jwt.decode(token, s.secret_key, algorithms=["HS256"])["sub"]
    except jwt.PyJWTError:
        return None


class AuthProvider(Protocol):
    async def authenticate(self, session: AsyncSession, email: str, password: str) -> User | None: ...


class LocalAuthProvider:
    async def authenticate(self, session: AsyncSession, email: str, password: str) -> User | None:
        u = (await session.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
        # verify against a dummy hash when the user is unknown, to keep timing similar
        ok = verify_password(password, u.password_hash if u else "scrypt$00$00")
        return u if (u and ok) else None


def domain_allowed(email: str, s: Settings) -> bool:
    allowed = [d.strip().lower() for d in s.auth_allowed_domains.split(",") if d.strip()]
    return not allowed or email.rsplit("@", 1)[-1].lower() in allowed


def is_admin_email(email: str, s: Settings) -> bool:
    return email.lower() in {e.strip().lower() for e in s.admin_emails.split(",") if e.strip()}
