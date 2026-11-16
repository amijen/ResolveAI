"""Tavily web search restricted to an allow-list of reliable vendor domains, with query sanitization."""
from __future__ import annotations

import re
from dataclasses import dataclass

from tavily import AsyncTavilyClient

from app.core.config import Settings, get_settings

_PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "<email>"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "<ip>"),
    (re.compile(r"\b[\w-]+(\.[\w-]+)*\.(internal|corp|local)\.[\w.-]+\b|\b[\w.-]*northstar\w*\.[\w.]+\b", re.I), "<internal-host>"),
    (re.compile(r"\b(?:gh[pousr]_|sk-|gsk_|pcsk_|tvly-|AKIA)[A-Za-z0-9_\-]{8,}\b"), "<secret>"),
    (re.compile(r"\b[A-Fa-f0-9]{32,}\b|\b[A-Za-z0-9+/_-]{40,}={0,2}"), "<secret>"),
    (re.compile(r"\+?\d[\d\s().-]{8,}\d"), "<phone>"),
]

# Security & Data Loss Prevention 
def sanitize_query(q: str) -> str:
    for pat, rep in _PATTERNS:
        q = pat.sub(rep, q)
    return re.sub(r"\s+", " ", q).strip()[:350]


_COMMUNITY_MARKERS = ("/answers/", "/q-and-a", "/community", "/forum", "/discussions", "stackoverflow", "reddit.", "/blog")


def _is_community(url: str) -> bool:
    u = url.lower()
    return any(m in u for m in _COMMUNITY_MARKERS)


@dataclass
class WebHit:
    title: str
    url: str
    content: str
    score: float


class WebSearch:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.client = AsyncTavilyClient(api_key=self.s.tavily_api_key)
        self.domains = [d.strip() for d in self.s.web_allowed_domains.split(",") if d.strip()]

    async def search(self, query: str, max_results: int = 5) -> list[WebHit]:
        r = await self.client.search(
            query=sanitize_query(query),
            search_depth="advanced",
            max_results=max_results,
            include_domains=self.domains,
            include_answer=False,
        )
        hits = [
            WebHit(x.get("title", ""), x.get("url", ""), x.get("content", ""), float(x.get("score", 0)))
            for x in r.get("results", [])
        ]
        return [h for h in hits if not _is_community(h.url)]
