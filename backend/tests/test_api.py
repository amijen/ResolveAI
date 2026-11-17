"""Offline API tests: SQLite + fake agent (no LLM / Pinecone / Tavily calls)."""
import json

import httpx
import pytest

from app.core import db
from app.core.config import get_settings


class FakeAgent:
    async def stream(self, message, history=None):
        yield "analyze", {"lang": "en"}
        yield "kb_retrieve", {}
        yield "final", {"answer": f"echo: {message} (history={len(history or [])})", "source_type": "kb",
                        "citations": [{"n": 1, "type": "kb", "label": "KB-IT-101"}], "suggest_ticket": False,
                        "lang": "en", "trace": ["fake"]}


@pytest.fixture
async def client(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", "admin@northstar.test")
    get_settings.cache_clear()
    db._engine = None
    db.init_engine("sqlite+aiosqlite:///:memory:")
    await db.create_all()
    from app.main import app
    app.state.agent = FakeAgent()
    from app.api.deps import limiter
    limiter.hits.clear()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c
    await db.dispose()
    get_settings.cache_clear()


async def register(c, email="bob@northstar.test", name="Bob"):
    r = await c.post("/api/v1/auth/register", json={"email": email, "name": name, "password": "s3cretpass"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def parse_sse(text):
    out = []
    for block in text.strip().split("\n\n"):
        ev, data = block.split("\n", 1)
        out.append((ev.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


async def test_auth_flow(client):
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    h = await register(client)
    me = (await client.get("/api/v1/auth/me", headers=h)).json()
    assert me["email"] == "bob@northstar.test" and me["role"] == "employee"
    assert (await client.post("/api/v1/auth/register", json={
        "email": "bob@northstar.test", "name": "Bob", "password": "s3cretpass"})).status_code == 409
    bad = await client.post("/api/v1/auth/login", json={"email": "bob@northstar.test", "password": "wrongpass1"})
    assert bad.status_code == 401
    ok = await client.post("/api/v1/auth/login", json={"email": "bob@northstar.test", "password": "s3cretpass"})
    assert ok.status_code == 200


async def test_admin_role_from_env(client):
    h = await register(client, "admin@northstar.test", "Admin")
    assert (await client.get("/api/v1/auth/me", headers=h)).json()["role"] == "it_admin"


async def test_chat_stream_and_history(client):
    h = await register(client)
    r = await client.post("/api/v1/chat", json={"message": "vpn is down"}, headers=h)
    ev = parse_sse(r.text)
    assert [e for e, _ in ev] == ["meta", "status", "status", "answer", "done"]
    conv_id = ev[0][1]["conversation_id"]
    assert ev[3][1]["content"].startswith("echo: vpn is down") and ev[3][1]["source_type"] == "kb"
    r2 = await client.post("/api/v1/chat", json={"message": "still down", "conversation_id": conv_id}, headers=h)
    assert "history=2" in parse_sse(r2.text)[3][1]["content"]
    msgs = (await client.get(f"/api/v1/conversations/{conv_id}/messages", headers=h)).json()
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]


async def test_conversations_are_private(client):
    h1 = await register(client)
    h2 = await register(client, "eve@northstar.test", "Eve")
    conv = parse_sse((await client.post("/api/v1/chat", json={"message": "hi"}, headers=h1)).text)[0][1]["conversation_id"]
    assert (await client.get(f"/api/v1/conversations/{conv}/messages", headers=h2)).status_code == 404
    assert (await client.post("/api/v1/chat", json={"message": "x", "conversation_id": conv}, headers=h2)).status_code == 404


async def test_rate_limit(client, monkeypatch):
    monkeypatch.setenv("CHAT_RATE_PER_MINUTE", "2")
    get_settings.cache_clear()
    h = await register(client)
    codes = [(await client.post("/api/v1/chat", json={"message": "hi"}, headers=h)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


async def test_tickets_and_feedback(client):
    h = await register(client)
    adm = await register(client, "admin@northstar.test", "Admin")
    ev = parse_sse((await client.post("/api/v1/chat", json={"message": "Zoom crashes"}, headers=h)).text)
    conv, mid = ev[0][1]["conversation_id"], ev[3][1]["message_id"]
    assert (await client.post(f"/api/v1/messages/{mid}/feedback", json={"rating": -1}, headers=h)).status_code == 201
    assert (await client.post(f"/api/v1/messages/{mid}/feedback", json={"rating": -1}, headers=adm)).status_code == 404

    d = (await client.get(f"/api/v1/tickets/draft?conversation_id={conv}", headers=h)).json()
    assert d["subject"] == "Zoom crashes" and "Employee: Zoom crashes" in d["description"]
    t = await client.post("/api/v1/tickets", json={**d, "priority": "high"}, headers=h)
    assert t.status_code == 201 and t.json()["ref"] == "NIT-00001" and t.json()["status"] == "open"

    assert len((await client.get("/api/v1/tickets", headers=h)).json()) == 1
    assert (await client.get("/api/v1/tickets?all=true", headers=adm)).json()[0]["id"] == 1
    assert (await client.patch("/api/v1/tickets/1", json={"status": "closed"}, headers=h)).status_code == 403
    done = await client.patch("/api/v1/tickets/1", json={"status": "in_progress"}, headers=adm)
    assert done.json()["status"] == "in_progress"
