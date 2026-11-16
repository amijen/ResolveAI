"""Knowledge-base retrieval: Pinecone semantic search (integrated embeddings) + Pinecone rerank."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from pinecone import Pinecone

from app.core.config import Settings, get_settings

FIELDS = ["chunk_text", "doc_id", "title", "section", "subsection", "topic", "last_updated"]


@dataclass
class KBHit:
    id: str
    doc_id: str
    title: str
    section: str
    subsection: str
    text: str
    search_score: float
    rerank_score: float = 0.0

    @property
    def label(self) -> str:
        part = self.subsection or self.section
        return f"{self.doc_id} — {part[:80]}"


class KBRetriever:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.index = Pinecone(api_key=self.s.pinecone_api_key).Index(self.s.pinecone_index)
        self.pc = Pinecone(api_key=self.s.pinecone_api_key)

    def _search(self, query: str) -> list[KBHit]:
        r = self.index.documents.search(
            namespace=self.s.pinecone_namespace,
            score_by=[{"type": "embed", "query": query, "field": "chunk_text"}],
            top_k=self.s.kb_search_top_k,
            include_fields=FIELDS,
        )
        hits = []
        for m in r.matches:
            d = m.to_dict()
            f = d.get("fields", d)
            hits.append(
                KBHit(
                    id=d.get("_id", ""),
                    doc_id=f.get("doc_id", ""),
                    title=f.get("title", ""),
                    section=f.get("section", ""),
                    subsection=f.get("subsection", ""),
                    text=f.get("chunk_text", ""),
                    search_score=float(d.get("_score", d.get("score", 0.0))),
                )
            )
        return hits

    def _rerank(self, query: str, hits: list[KBHit]) -> list[KBHit]:
        if not hits:
            return []
        res = self.pc.inference.rerank(
            model=self.s.rerank_model,
            query=query,
            documents=[{"id": h.id, "text": h.text} for h in hits],
            top_n=min(self.s.kb_rerank_top_n, len(hits)),
            return_documents=False,
        )
        out = []
        for rd in res.data:
            h = hits[rd.index]
            h.rerank_score = float(rd.score)
            out.append(h)
        return out

    async def retrieve(self, queries: list[str], rerank_query: str) -> list[KBHit]:
        """Search with every query variant (e.g. original + English), merge, then rerank."""
        results = await asyncio.gather(*[asyncio.to_thread(self._search, q) for q in dict.fromkeys(queries) if q])
        merged: dict[str, KBHit] = {}
        for hits in results:
            for h in hits:
                if h.id not in merged or h.search_score > merged[h.id].search_score:
                    merged[h.id] = h
        return await asyncio.to_thread(self._rerank, rerank_query, list(merged.values()))
