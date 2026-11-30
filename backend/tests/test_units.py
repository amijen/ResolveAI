import glob
from pathlib import Path

from app.ingestion.chunker import chunk_doc
from app.ingestion.parser import parse_docx
from app.retrieval.web import _is_community, sanitize_query

KB = Path(__file__).resolve().parents[2] / "Northstar_IT_Employee_Support_KB"


def test_sanitize_removes_personal_and_internal_data():
    q = "jane.doe@northstarhq.com cannot reach pam.internal.northstarhq.com from 10.148.0.2 token ghp_abcdefghij1234567890"
    out = sanitize_query(q)
    for leaked in ("jane.doe", "northstarhq", "10.148.0.2", "ghp_"):
        assert leaked not in out


def test_sanitize_keeps_technical_text():
    assert sanitize_query("gcloud auth login --update-adc fails with invalid_grant") == \
        "gcloud auth login --update-adc fails with invalid_grant"


def test_community_links_filtered():
    assert _is_community("https://learn.microsoft.com/en-us/answers/questions/123")
    assert not _is_community("https://docs.docker.com/engine/")


def test_every_kb_doc_chunks_and_code_blocks_are_intact():
    files = sorted(glob.glob(str(KB / "*.docx")))
    assert len(files) == 6
    for f in files:
        chunks = chunk_doc(parse_docx(Path(f)))
        assert chunks
        for c in chunks:
            assert c.text.count("```") % 2 == 0  # never split a code block
            assert c.text.startswith(c.doc_id)


def test_emergency_playbook_section_detected():
    chunks = chunk_doc(parse_docx(next(KB.glob("*106*.docx"))))
    scen = [c for c in chunks if c.subsection.startswith("Scenario A")]
    assert scen and "Emergency Playbooks" in scen[0].section


def test_normalize_citations_handles_gpt_oss_format():
    from app.agent.graph import _CITE, normalize_citations
    out = normalize_citations("Use OrbStack【1†L1-L4】 then verify【2†L5-L7】 and [3].")
    assert out == "Use OrbStack[1] then verify[2] and [3]."
    assert sorted({int(n) for n in _CITE.findall(out)}) == [1, 2, 3]
    assert normalize_citations("no citations here") == "no citations here"
