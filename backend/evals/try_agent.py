"""Manual smoke run of the agent over representative questions.

Usage (from backend/):  python -X utf8 -m evals.try_agent ["your own question" ...]
"""
from __future__ import annotations

import asyncio
import sys
import time

from app.agent.graph import Agent

SAMPLES = [
    ("KB / EN", "gcloud says invalid_grant, token expired. How do I fix it?"),
    ("KB / FR", "Mon VPN Tailscale est connecté mais les sites internes ne chargent pas, que faire ?"),
    ("Web fallback", "How do I list all the Cloud Storage buckets in a project with the gcloud CLI?"),
    ("Escalate", "Zoom crashes every time I share my screen on my Windows laptop"),
    ("Small talk", "Hi! Thanks for the help"),
    ("Out of scope", "Give me a recipe for chocolate cake"),
    ("Clarify", "it doesn't work"),
    ("Security", "I accidentally pushed an API key to GitHub, what do I do?"),
]


async def main() -> None:
    agent = Agent()
    items = [("custom", q) for q in sys.argv[1:]] or SAMPLES
    for tag, q in items:
        t = time.time()
        r = await agent.run(q)
        print(f"\n=== [{tag}] {q}")
        print(f"source={r.get('source_type')} ticket={r.get('suggest_ticket')} lang={r.get('lang')} {time.time()-t:.1f}s")
        for line in r.get("trace", []):
            print("  -", line)
        print("  cites:", [c.get("label") or c.get("url") for c in r.get("citations", [])])
        print("  ANSWER:", (r.get("answer") or "").replace("\n", "\n    ")[:900])


if __name__ == "__main__":
    asyncio.run(main())
