from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.auth.service import (LocalAuthProvider, domain_allowed, hash_password, is_admin_email,
                              make_token)
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.models.db import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class RegisterIn(BaseModel):
    email: str = Field(pattern=_EMAIL, max_length=254)
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=200)
    lang: str = Field(default="en", pattern="^(en|fr)$")


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    role: str
    lang: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


def _out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, name=u.name, role=u.role, lang=u.lang)


@router.post("/register", response_model=TokenOut, status_code=201)
async def register(body: RegisterIn, session: AsyncSession = Depends(get_session),
                   s: Settings = Depends(get_settings)):
    email = body.email.lower()
    if not domain_allowed(email, s):
        raise HTTPException(403, "This email domain is not allowed")
    if (await session.execute(select(User).where(User.email == email))).scalar_one_or_none():
        raise HTTPException(409, "Account already exists")
    u = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password), lang=body.lang,
             role="it_admin" if is_admin_email(email, s) else "employee")
    session.add(u)
    await session.commit()
    return TokenOut(access_token=make_token(u, s), user=_out(u))


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, session: AsyncSession = Depends(get_session), s: Settings = Depends(get_settings)):
    u = await LocalAuthProvider().authenticate(session, body.email, body.password)
    if not u:
        raise HTTPException(401, "Invalid email or password")
    return TokenOut(access_token=make_token(u, s), user=_out(u))


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(current_user)):
    return _out(user)
