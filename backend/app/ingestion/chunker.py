"""Structure-aware chunking: one chunk per Issue/Scenario/Option, or per section.

Rules: never split a code block; split oversized units on block boundaries only;
every chunk starts with a breadcrumb ("KB-IT-102 > Section > Issue") so the embedding
and the reranker see the context.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from app.ingestion.parser import Block, ParsedDoc

MAX_TOKENS = 600
MIN_TOKENS = 80  # tiny units are merged with the next unit of the same section


@dataclass
class Chunk:
    id: str
    doc_id: str
    title: str
    section: str
    subsection: str
    chunk_index: int
    topic: str
    lang: str
    last_updated: str
    owner: str
    source_hash: str
    text: str  # breadcrumb + body (what gets embedded and shown to the LLM)


TOPICS = {
    "KB-IT-101": "gcp",
    "KB-IT-102": "gcp",
    "KB-IT-103": "vpn-okta",
    "KB-IT-104": "github",
    "KB-IT-105": "docker",
    "KB-IT-106": "escalation",
}


def est_tokens(text: str) -> int:
    return int(len(text.split()) * 1.5) + 1  # conservative for code-heavy text


def _render(b: Block) -> str:
    if b.kind == "code":
        return f"```\n{b.text}\n```"
    if b.kind == "callout":
        return f"> {b.text}"
    return b.text


def _split_units(doc: ParsedDoc) -> list[tuple[str, str, list[Block]]]:
    """-> [(section, subsection, blocks)]"""
    units: list[tuple[str, str, list[Block]]] = []
    section, sub, cur = "Introduction", "", []

    def flush() -> None:
        if cur:
            units.append((section, sub, list(cur)))
            cur.clear()

    for b in doc.blocks:
        if b.kind == "section":
            flush()
            section, sub = b.text, ""
        elif b.kind == "subsection":
            flush()
            sub = b.text
            cur.append(Block("text", b.text))
        else:
            cur.append(b)
    flush()
    return units


def _pack(blocks: list[Block]) -> list[str]:
    """Group blocks into bodies <= MAX_TOKENS without splitting a block."""
    bodies, cur, size = [], [], 0
    for b in blocks:
        r = _render(b)
        t = est_tokens(r)
        if cur and size + t > MAX_TOKENS:
            bodies.append("\n".join(cur))
            cur, size = [], 0
        cur.append(r)
        size += t
    if cur:
        bodies.append("\n".join(cur))
    return bodies


def chunk_doc(doc: ParsedDoc, lang: str = "en") -> list[Chunk]:
    units = _split_units(doc)

    # merge tiny units into the following unit of the same section
    merged: list[tuple[str, str, list[Block]]] = []
    carry: tuple[str, str, list[Block]] | None = None
    for sec, sub, blocks in units:
        if carry and carry[0] == sec:
            blocks = carry[2] + blocks
            sub = carry[1] or sub
        elif carry:
            merged.append(carry)
        carry = None
        if est_tokens("\n".join(_render(b) for b in blocks)) < MIN_TOKENS and not sub:
            carry = (sec, sub, blocks)
        else:
            merged.append((sec, sub, blocks))
    if carry:
        merged.append(carry)

    chunks: list[Chunk] = []
    if doc.meta_text or doc.subtitle:
        info = f"{doc.doc_id} > {doc.title} > Document info\n{doc.subtitle}\n{doc.meta_text}".strip()
        merged.insert(0, ("Document info", "", [Block("text", info.split("\n", 1)[1])]))

    for sec, sub, blocks in merged:
        crumb = " > ".join(p for p in (doc.doc_id, doc.title, sec, sub[:90]) if p)
        for body in _pack(blocks):
            idx = len(chunks)
            text = f"{crumb}\n{body}"
            chunks.append(
                Chunk(
                    id=f"{doc.doc_id}-{idx:03d}",
                    doc_id=doc.doc_id,
                    title=doc.title,
                    section=sec,
                    subsection=sub,
                    chunk_index=idx,
                    topic=TOPICS.get(doc.doc_id, "general"),
                    lang=lang,
                    last_updated=doc.last_updated,
                    owner=doc.owner,
                    source_hash=hashlib.sha256(text.encode()).hexdigest()[:16],
                    text=text,
                )
            )
    return chunks
