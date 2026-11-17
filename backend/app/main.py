import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, chat, tickets
from app.core import db
from app.core.config import get_settings

settings = get_settings()
logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not getattr(app.state, "agent", None):  # tests inject a fake agent / engine beforehand
        from app.agent.graph import Agent
        app.state.agent = Agent(settings)
    if not db._engine:
        db.init_engine(settings.database_url)
    await db.create_all()
    yield
    await db.dispose()


app = FastAPI(title="ResolveAI", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(tickets.router)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
