"""LangGraph agent: analyze -> KB retrieve/grade -> (answer | web search/grade -> (answer | escalate))."""
from __future__ import annotations

import logging
import re
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.agent import prompts as P
from app.core.config import Settings, get_settings
from app.llm.client import LLM
from app.retrieval.kb import KBHit, KBRetriever
from app.retrieval.web import WebHit, WebSearch

log = logging.getLogger("agent")
_CITE = re.compile(r"\[(\d+)\]")
_FANCY_CITE = re.compile(r"【\s*(\d+)[^】]*】")  # gpt-oss sometimes writes 【1†L1-L4】 instead of [1]
_CITE_REMINDER = ("\n\nIMPORTANT: your previous reply had no valid citations. Rewrite it citing sources inline "
                  "ONLY as [1], [2] (square brackets around the source number), at the end of each step.")


def normalize_citations(ans: str) -> str:
    return _FANCY_CITE.sub(lambda m: f"[{m.group(1)}]", ans)


class State(TypedDict, total=False):
    message: str
    history: list[dict[str, str]]
    lang: str
    intent: str
    standalone_query: str
    query_en: str
    clarifying_question: str
    security_incident: bool
    kb_hits: list[KBHit]
    kb_sufficient: bool
    web_hits: list[WebHit]
    web_sufficient: bool
    answer: str
    source_type: str  # kb | web | clarify | chat | none
    citations: list[dict[str, Any]]
    suggest_ticket: bool
    trace: list[str]


def _fmt_history(history: list[dict[str, str]], n: int = 6) -> str:
    return "\n".join(f"{m['role']}: {m['content'][:500]}" for m in history[-n:]) or "(none)"


class Agent:
    def __init__(self, settings: Settings | None = None, llm: LLM | None = None,
                 kb: KBRetriever | None = None, web: WebSearch | None = None):
        self.s = settings or get_settings()
        self.llm = llm or LLM(self.s)
        self.kb = kb or KBRetriever(self.s)
        self.web = web or WebSearch(self.s)
        self.graph = self._build()

    # ---------- nodes ----------
    async def analyze(self, st: State) -> State:
        user = f"Conversation so far:\n{_fmt_history(st.get('history', []))}\n\nLatest user message:\n{st['message']}"
        try:
            d = await self.llm.json(self.s.llm_model_small, P.ANALYZE, user)
        except Exception as e:  # degrade: treat as an English IT issue with the raw text
            log.warning("analyze failed: %s", e)
            d = {"_failed": True}
        lang = d.get("lang") if d.get("lang") in ("en", "fr") else "en"
        intent = d.get("intent") if d.get("intent") in ("it_issue", "smalltalk", "out_of_scope", "clarify") else "it_issue"
        q = (d.get("standalone_query") or st["message"]).strip()
        return {
            "lang": lang, "intent": intent, "standalone_query": q,
            "query_en": (d.get("query_en") or q).strip(),
            "clarifying_question": (d.get("clarifying_question") or "").strip(),
            "security_incident": bool(d.get("security_incident")),
            "trace": [f"analyze: lang={lang} intent={intent} sec={bool(d.get('security_incident'))} q_en={q!r}"
                      + (" (analyze failed, fallback)" if d.get("_failed") else "")],
        }

    async def chat_reply(self, st: State) -> State:
        ans = await self.llm.text(self.s.llm_model_small, P.CHAT_REPLY.format(lang_name=P.LANG_NAME[st["lang"]]),
                                  st["message"], max_tokens=600)
        return {"answer": ans, "source_type": "chat", "citations": [], "suggest_ticket": False,
                "trace": st["trace"] + ["chat_reply"]}

    async def clarify(self, st: State) -> State:
        q = st.get("clarifying_question") or st["standalone_query"]
        return {"answer": q, "source_type": "clarify", "citations": [], "suggest_ticket": False,
                "trace": st["trace"] + ["clarify"]}

    async def kb_retrieve(self, st: State) -> State:
        queries = [st["standalone_query"], st["query_en"]]
        try:
            # rerank on the user's own wording when English (most faithful); on the English rewrite when French
            rq = st["standalone_query"] if st["lang"] == "en" else st["query_en"]
            hits = await self.kb.retrieve(queries, rerank_query=rq)
        except Exception as e:
            log.error("kb retrieve failed: %s", e)
            hits = []
        top = hits[0].rerank_score if hits else 0.0
        return {"kb_hits": hits, "trace": st["trace"] + [f"kb_retrieve: n={len(hits)} top_rerank={top:.3f}"]}

    async def grade_kb(self, st: State) -> State:
        hits = st.get("kb_hits", [])
        if not hits or hits[0].rerank_score < self.s.kb_min_rerank_score:
            return {"kb_sufficient": False, "trace": st["trace"] + ["grade_kb: below score gate"]}
        srcs = "\n\n".join(f"[{i+1}] {h.label}\n{h.text[:1500]}" for i, h in enumerate(hits[:3]))
        try:
            d = await self.llm.json(self.s.llm_model_small, P.GRADE,
                                    f"Employee problem: {st['standalone_query']}\n\nSources:\n{srcs}")
            ok = bool(d.get("sufficient"))
            why = d.get("reason", "")
        except Exception as e:
            log.warning("grade_kb failed: %s", e)
            ok, why = True, f"grader error, trusting score ({e.__class__.__name__})"
        return {"kb_sufficient": ok, "trace": st["trace"] + [f"grade_kb: sufficient={ok} ({why})"]}

    async def _generate(self, system: str, user: str, n_sources: int) -> tuple[str, list[int]]:
        """Generate an answer and return it with its valid citation numbers; retry once if none are usable."""
        ans, used = "", []
        for attempt in range(2):
            ans = normalize_citations(await self.llm.text(
                self.s.llm_model_main, system, user + (_CITE_REMINDER if attempt else ""), max_tokens=2000))
            used = sorted({int(n) for n in _CITE.findall(ans) if 1 <= int(n) <= n_sources})
            if used:
                break
        return ans, used

    async def answer_kb(self, st: State) -> State:
        hits = st["kb_hits"]
        ctx = "\n\n".join(f"[{i+1}] {h.label}\n{h.text}" for i, h in enumerate(hits))
        ans, used = await self._generate(
            P.ANSWER_KB.format(lang_name=P.LANG_NAME[st["lang"]]),
            f"Employee problem: {st['standalone_query']}\n\nKB sources:\n{ctx}", len(hits))
        if not used:  # groundedness gate: no valid citation -> do not show the answer
            return {"answer": "", "kb_sufficient": False, "trace": st["trace"] + ["answer_kb: no valid citation -> reject"]}
        cites = [{"n": n, "type": "kb", "label": hits[n-1].label, "doc_id": hits[n-1].doc_id,
                  "section": hits[n-1].section, "score": round(hits[n-1].rerank_score, 3)} for n in used]
        if st.get("security_incident"):
            ans += P.MESSAGES["security_note"][st["lang"]]
        return {"answer": ans, "source_type": "kb", "citations": cites,
                "suggest_ticket": bool(st.get("security_incident")),
                "trace": st["trace"] + [f"answer_kb: cited={used}"]}

    async def web_search(self, st: State) -> State:
        try:
            hits = await self.web.search(st["query_en"])
        except Exception as e:
            log.error("web search failed: %s", e)
            hits = []
        return {"web_hits": hits, "trace": st["trace"] + [f"web_search: n={len(hits)}"]}

    async def grade_web(self, st: State) -> State:
        hits = st.get("web_hits", [])
        if not hits:
            return {"web_sufficient": False, "trace": st["trace"] + ["grade_web: no results"]}
        srcs = "\n\n".join(f"[{i+1}] {h.title} ({h.url})\n{h.content[:1200]}" for i, h in enumerate(hits[:4]))
        try:
            d = await self.llm.json(self.s.llm_model_small, P.GRADE_WEB,
                                    f"Employee problem: {st['query_en']}\n\nSources:\n{srcs}")
            ok, why = bool(d.get("sufficient")), d.get("reason", "")
        except Exception as e:
            log.warning("grade_web failed: %s", e)
            ok, why = False, "grader error"
        return {"web_sufficient": ok, "trace": st["trace"] + [f"grade_web: sufficient={ok} ({why})"]}

    async def answer_web(self, st: State) -> State:
        hits = st["web_hits"][:4]
        ctx = "\n\n".join(f"[{i+1}] {h.title} ({h.url})\n{h.content[:1500]}" for i, h in enumerate(hits))
        ans, used = await self._generate(
            P.ANSWER_WEB.format(lang_name=P.LANG_NAME[st["lang"]]),
            f"Employee problem: {st['standalone_query']}\n\nOfficial documentation excerpts:\n{ctx}", len(hits))
        if not used:
            return {"answer": "", "web_sufficient": False, "trace": st["trace"] + ["answer_web: no valid citation -> reject"]}
        cites = [{"n": n, "type": "web", "label": hits[n-1].title, "url": hits[n-1].url} for n in used]
        full = f"{P.MESSAGES['web_prefix'][st['lang']]}\n\n{ans}"
        if st.get("security_incident"):
            full += P.MESSAGES["security_note"][st["lang"]]
        return {"answer": full, "source_type": "web", "citations": cites,
                "suggest_ticket": bool(st.get("security_incident")),
                "trace": st["trace"] + [f"answer_web: cited={used}"]}

    async def escalate(self, st: State) -> State:
        return {"answer": P.MESSAGES["escalate"][st.get("lang", "en")], "source_type": "none", "citations": [],
                "suggest_ticket": True, "trace": st.get("trace", []) + ["escalate"]}

    # ---------- routing ----------
    @staticmethod
    def _after_analyze(st: State) -> str:
        return {"smalltalk": "chat_reply", "out_of_scope": "chat_reply", "clarify": "clarify"}.get(st["intent"], "kb_retrieve")

    @staticmethod
    def _after_grade_kb(st: State) -> str:
        if st.get("kb_sufficient"):
            return "answer_kb"
        return "escalate" if st.get("security_incident") else "web_search"  # never improvise on security incidents

    @staticmethod
    def _after_answer_kb(st: State) -> str:
        if st.get("answer"):
            return END
        return "escalate" if st.get("security_incident") else "web_search"

    @staticmethod
    def _after_grade_web(st: State) -> str:
        return "answer_web" if st.get("web_sufficient") else "escalate"

    @staticmethod
    def _after_answer_web(st: State) -> str:
        return END if st.get("answer") else "escalate"

    def _build(self):
        g = StateGraph(State)
        for name in ("analyze", "chat_reply", "clarify", "kb_retrieve", "grade_kb", "answer_kb",
                     "web_search", "grade_web", "answer_web", "escalate"):
            g.add_node(name, getattr(self, name))
        g.set_entry_point("analyze")
        g.add_conditional_edges("analyze", self._after_analyze)
        g.add_edge("kb_retrieve", "grade_kb")
        g.add_conditional_edges("grade_kb", self._after_grade_kb)
        g.add_conditional_edges("answer_kb", self._after_answer_kb)
        g.add_edge("web_search", "grade_web")
        g.add_conditional_edges("grade_web", self._after_grade_web)
        g.add_conditional_edges("answer_web", self._after_answer_web)
        for n in ("chat_reply", "clarify", "escalate"):
            g.add_edge(n, END)
        return g.compile()

    # User Experience (UX) and Enterprise Frontend integration
    async def stream(self, message: str, history: list[dict[str, str]] | None = None):
        """Yield (node_name, update) as each graph node finishes, then ("final", merged_state)."""
        state: dict[str, Any] = {}
        try:
            async for chunk in self.graph.astream({"message": message, "history": history or []},
                                                  {"recursion_limit": 25}, stream_mode="updates"):
                for node, upd in chunk.items():
                    state.update(upd)
                    yield node, upd
        except Exception as e:
            log.exception("agent failed: %s", e)
            state = {"answer": P.MESSAGES["escalate"][state.get("lang", "en")], "source_type": "none",
                     "citations": [], "suggest_ticket": True, "lang": state.get("lang", "en"),
                     "trace": state.get("trace", []) + [f"fatal: {e.__class__.__name__}"]}
        yield "final", state

    async def run(self, message: str, history: list[dict[str, str]] | None = None) -> State:
        try:
            return await self.graph.ainvoke({"message": message, "history": history or []},
                                            {"recursion_limit": 25})
        except Exception as e:  # last resort: never crash the chat, escalate politely
            log.exception("agent failed: %s", e)
            return {"answer": P.MESSAGES["escalate"]["en"], "source_type": "none", "citations": [],
                    "suggest_ticket": True, "trace": [f"fatal: {e.__class__.__name__}"]}
