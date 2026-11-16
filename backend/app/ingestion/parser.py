"""Parse a Northstar KB .docx into ordered blocks.

KB docs do not use Word heading styles. Structure is detected from bold paragraphs:
  * "N. Title"                    -> section heading (short, no trailing period)
  * "Issue: ..." / "Scenario ..." / "Option ..." -> sub-section (one problem / scenario)
Tables are converted to text: 1x1 tables are code blocks or callouts, others are
rendered row by row ("Header: value; ...").
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import docx
from docx.table import Table
from docx.text.paragraph import Paragraph

_SECTION_RE = re.compile(r"^\d+\.\s+\S")
_SUBSECTION_RE = re.compile(r"^(Issue:|Scenario\s+[A-Z]\b|Option\s+[A-Z]\b)", re.I)
_CALLOUT_RE = re.compile(r"^(TIP|NOTE|WARNING|IMPORTANT|CRITICAL|CAUTION)\b", re.I)
_DOC_ID_RE = re.compile(r"(KB-IT-\d+)")


@dataclass
class Block:
    kind: str  # section | subsection | text | code | callout | table
    text: str


@dataclass
class ParsedDoc:
    doc_id: str
    title: str
    subtitle: str
    owner: str = ""
    last_updated: str = ""
    meta_text: str = ""
    source_file: str = ""
    blocks: list[Block] = field(default_factory=list)


def _is_bold(p: Paragraph) -> bool:
    runs = [r for r in p.runs if r.text.strip()]
    return bool(runs) and all(r.bold for r in runs)


def _table_to_block(t: Table) -> Block | None:
    rows = [[c.text.strip() for c in r.cells] for r in t.rows]
    # merged cells repeat their text; dedupe consecutive duplicates in each row
    rows = [[c for i, c in enumerate(r) if i == 0 or c != r[i - 1]] for r in rows]
    if not rows or not any(any(r) for r in rows):
        return None
    if len(rows) == 1 and len(rows[0]) == 1:
        text = rows[0][0]
        return Block("callout" if _CALLOUT_RE.match(text) else "code", text)
    header = rows[0]
    if len(rows) > 2 and len(header) >= 2:
        lines = []
        for r in rows[1:]:
            lines.append("; ".join(f"{h}: {v}" for h, v in zip(header, r) if v))
        return Block("table", "\n".join(lines))
    return Block("table", "\n".join("; ".join(r) for r in rows))


def parse_docx(path: Path) -> ParsedDoc:
    d = docx.Document(str(path))
    m = _DOC_ID_RE.search(path.name)
    doc_id = m.group(1) if m else path.stem
    doc = ParsedDoc(doc_id=doc_id, title="", subtitle="", source_file=path.name)

    seen_paragraphs = 0
    for el in d.element.body.iterchildren():
        if el.tag.endswith("}p"):
            p = Paragraph(el, d)
            text = p.text.strip()
            if not text:
                continue
            seen_paragraphs += 1
            if seen_paragraphs == 1 and doc_id in text:  # banner line
                continue
            if not doc.title:
                doc.title = text
                continue
            if not doc.subtitle and not doc.blocks:
                doc.subtitle = text
                continue
            bold = _is_bold(p)
            if bold and _SUBSECTION_RE.match(text):
                doc.blocks.append(Block("subsection", text))
            elif bold and _SECTION_RE.match(text) and len(text) <= 80 and (not text.endswith(".") or text.endswith("...")):
                doc.blocks.append(Block("section", text))
            else:
                doc.blocks.append(Block("text", text))
        elif el.tag.endswith("}tbl"):
            blk = _table_to_block(Table(el, d))
            if blk is None:
                continue
            if not doc.blocks and not doc.meta_text:  # metadata table right after the subtitle
                doc.meta_text = blk.text
                mo = re.search(r"Owner:\s*([^;\n]+)", blk.text)
                ml = re.search(r"Last Updated:\s*([\d-]+)", blk.text)
                doc.owner = mo.group(1).strip() if mo else ""
                doc.last_updated = ml.group(1) if ml else ""
                continue
            doc.blocks.append(blk)
    return doc
