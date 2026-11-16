"""Ingest the KB into Pinecone (document-schema index with integrated embeddings).

Usage (from backend/):
  python -m app.ingestion.run --path ../Northstar_IT_Employee_Support_KB --namespace kb-v1 [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from app.core.config import get_settings
from app.ingestion.chunker import Chunk, chunk_doc, est_tokens
from app.ingestion.parser import parse_docx


def to_document(c: Chunk) -> dict:
    doc = {
        "_id": c.id,
        "chunk_text": c.text,
        "title": c.title,
        "doc_id": c.doc_id,
        "section": c.section,
        "subsection": c.subsection,
        "chunk_index": c.chunk_index,
        "topic": c.topic,
        "lang": c.lang,
        "last_updated": c.last_updated,
        "owner": c.owner,
        "source_hash": c.source_hash,
    }
    return {k: v for k, v in doc.items() if v not in ("", None)}


def main() -> int:
    s = get_settings()
    ap = argparse.ArgumentParser()
    ap.add_argument("--path", required=True)
    ap.add_argument("--namespace", default=s.pinecone_namespace)
    ap.add_argument("--dry-run", action="store_true", help="parse/chunk only, no upsert")
    ap.add_argument("--report", default="ingestion_report.json")
    a = ap.parse_args()

    files = sorted(Path(a.path).glob("*.docx"))
    if not files:
        print("No .docx files found", file=sys.stderr)
        return 1

    chunks: list[Chunk] = []
    for f in files:
        cs = chunk_doc(parse_docx(f))
        if not cs:
            print(f"FAIL: {f.name} produced 0 chunks", file=sys.stderr)
            return 1
        chunks.extend(cs)
        print(f"{cs[0].doc_id}: {len(cs)} chunks")
    print(f"Total chunks: {len(chunks)} (~{sum(est_tokens(c.text) for c in chunks)} tokens)")
    if a.dry_run:
        return 0

    from pinecone import Pinecone

    index = Pinecone(api_key=s.pinecone_api_key).Index(s.pinecone_index)
    docs = [to_document(c) for c in chunks]
    for i in range(0, len(docs), 20):  # embedding indexes accept fewer docs per request
        index.documents.upsert(namespace=a.namespace, documents=docs[i : i + 20])

    count = 0
    for _ in range(30):  # upsert is applied asynchronously
        time.sleep(3)
        ns = index.describe_index_stats().namespaces.get(a.namespace)
        count = getattr(ns, "vector_count", 0) if ns else 0
        if count >= len(chunks):
            break
    report = {
        "namespace": a.namespace,
        "expected": len(chunks),
        "indexed": count,
        "docs": sorted({c.doc_id for c in chunks}),
    }
    Path(a.report).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(report)
    return 0 if count == len(chunks) else 2


if __name__ == "__main__":
    raise SystemExit(main())