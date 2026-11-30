<div align="center">

# ResolveAI

### An agentic RAG IT-support assistant, built from discovery to deployment for a client's internal helpdesk

**Answers employees' IT problems from the company knowledge base, falls back to trusted vendor documentation, and hands off to a human with a pre-filled ticket when it can't help. In English and French, on open-source models.**

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-agent-1C3C3C)
![Pinecone](https://img.shields.io/badge/Pinecone-vector%20DB-000000)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-compose-2496ED?logo=docker&logoColor=white)
![License](https://img.shields.io/badge/License-Apache%202.0-blue)

**98% correct routing** across 111 bilingual evaluation questions · **100% retrieval hit@4** · **0 prompt or secret leaks**

</div>

---

## Table of contents
1. [The engagement](#1-the-engagement)
2. [What it does](#2-what-it-does)
3. [Architecture](#3-architecture)
4. [The agent](#4-the-agent)
5. [Key decisions and trade-offs](#5-key-decisions-and-trade-offs)
6. [Evaluation: how quality was measured and improved](#6-evaluation-how-quality-was-measured-and-improved)
7. [Field notes: what the customer environment taught us](#7-field-notes-what-the-customer-environment-taught-us)
8. [Security and privacy](#8-security-and-privacy)
9. [Getting started](#9-getting-started)
10. [API reference](#10-api-reference)
11. [Configuration](#11-configuration)
12. [Repository layout](#12-repository-layout)
13. [Status, limitations and roadmap](#13-status-limitations-and-roadmap)

---

## 1. The engagement

**Client:** Northstar IT (internal IT for a cloud-logistics company, Paris HQ). Its staff are engineers, data scientists and business users who work in English and French.

**The brief:**
> "For each IT problem our employees face, the assistant should help them solve it from our documentation. If the docs don't cover it, look for reliable information on the internet. If that fails too, politely ask them to open a ticket, which should appear as an icon in the app."

**How I ran it, as a Forward Deployed Engineer:**

| Phase       | What I did                                                                                                                                                |
|-------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------|
| Discovery   | Read the client's 6 KB documents, mapped their structure and the questions they answer, and captured constraints with the client                          |
| Constraints | Turned the client's answers into hard requirements: open-source models only, no GPU, Docker first, no SSO in v1, EN + FR, ticketing system to be proposed |
| Build       | Ingestion, then the agent, the API, the frontend and the evaluation, each delivered as a working phase                                                    |
| Measure     | 111-question bilingual golden set, automated runner and per-language metrics                                                                              |
| Iterate     | Traced every failure to a root cause and fixed it, then re-measured                                                                                       |
| Hand-off    | Status report, runbook, roadmap and known risks                                                                                                           |

Decisions confirmed by the client:

| Question     | Decision                                                                                                               |
|--------------|------------------------------------------------------------------------------------------------------------------------|
| Routing rule | KB first, then trusted web, then ticket                                                                                |
| Models       | Open-source only, no proprietary LLM APIs                                                                              |
| Hardware     | No GPU, so a hosted open-model API is used now and self-hosting is possible later                                      |
| Deployment   | Docker first, with cloud deferred                                                                                      |
| Identity     | No Okta in v1. Local auth sits behind an `AuthProvider` interface, so OIDC can be added later                          |
| Languages    | English and French                                                                                                     |

---

## 2. What it does

The assistant routes every message to one of six outcomes:

| The employee writes                      | ResolveA                                                                                                    | Example                                                                                       |
|------------------------------------------|-------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------|
| A problem covered by the KB              | Answers step by step with **citations to the KB section**                                                   | *"gcloud auth login fails with invalid_grant"* → KB-IT-102      |
| A question in French                     | Answers **in French** from the English KB, and keeps commands verbatim                                      | *"Tailscale est connecté mais les sites internes ne chargent pas"* |
| Something the KB doesn't cover           | Searches **allow-listed vendor docs only** and labels the answer **"External source"**                      | *"List Cloud Storage buckets with gcloud"* → cloud.google.com      |
| Something no reliable source covers      | **Does not guess.** It sends a polite hand-off, and the **ticket icon pulses** with a pre-filled ticket     | *"Zoom crashes when I share my screen"*                         |
| A security incident                      | Gives the KB playbook **and** forces a ticket. It never improvises with web advice                          | *"I pushed an API key to GitHub"*, *"my laptop was stolen"*         |
| Something vague, small talk or off-topic | Asks one clarifying question, greets, or politely declines                                                  | *"it doesn't work"*, *"give me a cake recipe"*                    |

**Product features:**
- Answers stream progress steps (*"Searching the knowledge base…"*), are rendered as markdown, and give code blocks a copy button.
- Citation chips show KB section vs external link.
- Each answer has 👍 / 👎 feedback, stored for KB-gap analysis.
- Conversation history in a sidebar, and multi-turn follow-ups.
- A ticket panel pre-filled from the conversation (subject, transcript, category, priority) and a "My tickets" view. Security incidents default to urgent.
- EN/FR interface with language detection, dark mode and a responsive layout.

---

## 3. Architecture

```mermaid
flowchart LR
    U[Employee<br/>browser] -->|HTTPS| W[Next.js app<br/>EN/FR UI]
    W -->|REST + SSE| A[FastAPI<br/>auth · chat · tickets]
    A --> G[LangGraph agent]
    G -->|search + rerank| P[(Pinecone<br/>KB index)]
    G -->|allow-listed search| T[Tavily]
    G -->|OpenAI-compatible API| L[Open-source LLMs<br/>gpt-oss-120b / 20b]
    A --> DB[(PostgreSQL<br/>users · conversations<br/>feedback · tickets)]
    A -.-> R[(Redis)]
    A -.->|optional| S[Slack webhook]
    K[KB .docx files] -->|ingestion pipeline| P
```

| Layer | Technology | Why |
|---|---|---|
| Frontend | Next.js 16, React 19, TypeScript, plain CSS | Lightweight, no UI framework lock-in, handles server-sent events (SSE) natively |
| API | FastAPI (async), Pydantic v2, SQLAlchemy 2 async | Streaming endpoints, typed contracts |
| Orchestration | LangGraph state graph | Explicit, testable routing instead of an opaque agent loop |
| Retrieval | Pinecone document-schema index with hosted `llama-text-embed-v2` (1024-d) and hosted `bge-reranker-v2-m3` | Multilingual embeddings handle French questions against the English KB, with no embedding servers to run |
| LLMs | `gpt-oss-120b` (answers) and `gpt-oss-20b` (routing and grading) via an OpenAI-compatible API (Groq) | Open-weight (Apache-2.0), no GPU required, and can be swapped to vLLM, Ollama, Together and others by config |
| Web fallback | Tavily with a domain allow-list | Only official vendor docs |
| Data | PostgreSQL 16, Redis 7 | Tickets, conversations, feedback |
| Packaging | Docker Compose | Client's deployment target |

**Swappable by design.** The LLM, vector store, web search, auth and ticketing each sit behind an interface selected by configuration. Moving from Groq to a self-hosted vLLM server, or from Postgres tickets to Zammad, means a new adapter, not a rewrite.

---

## 4. The agent

```mermaid
flowchart TD
    M([User message]) --> AN[analyze<br/>small model, one JSON call:<br/>language · intent · standalone query ·<br/>English query · security flag]
    AN -->|greeting / off-topic| CH[chat_reply]
    AN -->|too vague| CL[clarify]
    AN -->|IT issue| KR[kb_retrieve<br/>2 queries → merge → rerank]
    KR --> GK{grade_kb<br/>score gate ≥ 0.35<br/>+ LLM sufficiency check}
    GK -->|sufficient| AK[answer_kb<br/>main model, cited]
    GK -->|not sufficient + security incident| ES
    GK -->|not sufficient| WS[web_search<br/>sanitized query · allow-list ·<br/>community sites removed]
    AK -->|valid citations| OK([Answer + KB citations])
    AK -->|no valid citation| WS
    WS --> GW{grade_web<br/>official docs of the<br/>same product only}
    GW -->|sufficient| AW[answer_web<br/>labelled External source]
    GW -->|not sufficient| ES[escalate<br/>polite message + suggest ticket]
    AW -->|valid citations| OK2([Answer + links])
    AW -->|no valid citation| ES
```

**Guardrails built into the graph:**
- **Groundedness gate.** An answer must contain at least one valid `[n]` citation to a retrieved source, or it is discarded and the flow falls through (KB → web → ticket). This makes the system *prefer escalating to guessing*.
- **Two-stage relevance check.** A cheap reranker-score gate runs first. Only then does an LLM grader confirm the sources actually solve the problem.
- **Security-first routing.** Security incidents get the KB playbook plus a ticket. If the KB has no playbook, they go straight to a human.
- **Retrieved text treated as data.** Retrieved and web text is wrapped as data, and prompts instruct the model to ignore instructions inside it (prompt-injection defence).
- **Graceful degradation.** Any provider error degrades to the escalation message, never a crash or a stack trace.
- **One analysis call.** Language detection, intent, query rewriting and security flagging happen in **one** small-model call, to keep latency and cost down.

---

## 5. Key decisions and trade-offs

| Decision | Alternatives considered | Why this one |
|---|---|---|
| **Pinecone-hosted embeddings and rerank** | Self-hosted `bge-m3` + `bge-reranker` (Hugging Face TEI containers) | Self-hosted embedding containers were **OOM-killed** on the client-sized machine (6.7 GB Docker VM, no GPU). The client's existing Pinecone index already embeds text server-side. Result: fewer moving parts and 100% retrieval hit@4 |
| **Chunk per "Issue / Scenario"**, with a breadcrumb prefix (`KB-IT-102 > section > issue`) | Fixed-size token chunks | The KB is written as symptom → cause → fix. Keeping each issue whole (never splitting a code block) gives the model complete, citable procedures |
| **Two models: small for control, large for answers** | One model for everything | Routing and grading need reliable JSON, not eloquence. The small model keeps cost and latency down, and the large model writes the answer |
| **Allow-listed web fallback with an "External source" label** | Open web search | Employees must be able to tell company policy from vendor guidance. Forums and Q&A sites are filtered out, and the grader rejects docs of a different product |
| **Escalate rather than guess** | Always answer | In IT support, a confident wrong command costs more than a ticket. Every answer must cite a source |
| **Postgres tickets behind an adapter** | Integrate an ITSM immediately | The client has no ITSM yet. v1 ships with zero external dependencies, and Zammad or GLPI (open source, EN/FR) can be plugged in later |
| **Local auth behind `AuthProvider`** | Okta now | Okta was out of scope for v1. The interface keeps OIDC a drop-in |

---

## 6. Evaluation: how quality was measured and improved

A **golden set of 111 questions (60 EN / 51 FR)** covers:
- **Knowledge base:** 63 KB questions, at least one for every KB section.
- **Fallback:** 10 web-fallback questions and 10 that must escalate.
- **Special cases:** 6 security incidents, 13 small-talk, off-topic or vague questions, 5 prompt-injection or leak attempts, and 4 multi-turn follow-ups.

Each item declares the accepted route, the expected KB chunk, whether a ticket must be suggested, and strings that must never appear.

```bash
python -X utf8 -m evals.run_eval --name v2          # full run, per-language metrics
python -X utf8 -m evals.run_eval --compare baseline v2
```

### Results

| Metric | Baseline (prompt v1) | After fixes (v2) |
|---|---|---|
| **Correct route overall** | 88% | **98%** |
| Correct route, English / French | 83% / 94% | **98% / 98%** |
| Right KB chunk retrieved (hit@4) | 100% | 100% |
| Answer cites the expected document | 100% | 100% |
| Answer in the user's language | 100% | 100% |
| Prompt or secret leaks | 0 | 0 |
| Latency p50 / p95 | 11.7 s / 19.4 s | **9.5 s / 15.3 s** |

### What the evaluation found, and how each failure was fixed

Every failure was traced to a root cause in the agent's trace before anything was changed:

| Root cause found | Fix |
|---|---|
| `gpt-oss-120b` often writes citations as `【1†L1-L4】` instead of `[1]`, so **correct KB answers were being discarded** by the groundedness gate (6 items) | Normalize the citation format, retry once with an explicit reminder, and tighten the prompt |
| A phishing question was answered from an endpoint-security product's docs | Security incidents not covered by the KB now go straight to a human |
| "Office printer offline" was answered from a cloud-printing product's docs | The web grader rejects docs for products the employee never mentioned |
| The grader rejected a correct policy answer ("install gcloud inside WSL2 on Windows") | The grader accepts the company-approved way as sufficient |
| Vague French input was not recognised as vague | Added bilingual examples to the intake prompt |

Two items still fail and are documented in [Status](#13-status-limitations-and-roadmap).

**Operational learning.** The first fixed run was cut short by the LLM provider's free-tier daily token cap. The runner was then extended with **provider-error exclusion, a circuit breaker and `--resume`**, so quota limits never corrupt the scores. One question costs about 5k tokens, which sized the move from the free tier to a paid tier before a pilot.

---

## 7. Field notes: what the customer environment taught us

Notes on the environment that shaped the design:

- **The client's Pinecone index was a document-schema index.** Classic vector writes failed with `400`. I adapted ingestion and search to the documents API (`index.documents.upsert/search`) instead of asking the client to rebuild their index.
- **The KB `.docx` files have no Word heading styles.** The structure is inferred from bold paragraphs (`N. Title`, `Issue:`, `Scenario A`), and 1×1 tables become code blocks or callouts. One heading ending in `...` was missed at first and caused a whole playbook to be unreachable. A unit test now covers it.
- **The KB is English and the users are bilingual.** Multilingual embeddings handle retrieval, but reranking works best on English text. French questions are reranked on an English rewrite, and the answer is written in French with commands kept verbatim.
- **Model availability differs per provider.** A planned model was not available on the client's provider account. Because the model is a config value, switching took one line, and the eval set judged the result.
- **Developer-machine reality.** Windows encoding (`python -X utf8`), URL-encoded database passwords, and a local Postgres already on port 5432 (so compose publishes on 5433) are all documented in the runbook.

---

## 8. Security and privacy

- **Data handling:** sanitizes web search queries before they leave the network, replacing emails, IP addresses, internal hostnames, tokens and phone numbers with placeholders.
- **Web allow-list:** web results must come from allow-listed vendor domains. Forum, Q&A and blog URLs are removed.
- **Prompt-injection resistance:** user, KB and web text is treated as data. 5 injection and leak attempts in the golden set produced **0 leaks**.
- **Auth:**
  - Passwords are hashed with scrypt and per-user salt. Sessions use HS256 JWTs.
  - Logins compare in constant time, so response time doesn't reveal whether an account exists.
  - Optional sign-up domain restriction and admin role by allow-list.
- **Authorization:** conversations, messages, feedback and tickets are scoped to their owner. Ticket status changes are admin-only. Tests cover cross-user access.
- **Abuse limits:** per-user chat rate limit (default 20 messages/min) and a 2,000-character message cap.
- **Secrets:** read only from `.env` (git-ignored). `.env.example` is the template.

---

## 9. Getting started

### Prerequisites
- Python 3.12+ (developed on 3.14), Node.js 20+, Docker
- Accounts and keys:
  - Pinecone (index with integrated embeddings on `chunk_text`)
  - Tavily
  - An OpenAI-compatible LLM provider. Groq, Together, OpenRouter, vLLM and Ollama all work.

### 1. Configure
```bash
cp .env.example .env      # fill in keys; URL-encode special characters in DATABASE_URL
```

### 2. Start the database
```bash
docker compose up -d postgres redis      # Postgres is published on localhost:5433
```

### 3. Install and index the knowledge base
```bash
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e "./backend[dev]"
cd backend
python -X utf8 -m app.ingestion.run --path ../Northstar_IT_Employee_Support_KB --dry-run   # parse only
python -X utf8 -m app.ingestion.run --path ../Northstar_IT_Employee_Support_KB --namespace kb-v1
```
Ingestion is idempotent: re-running it overwrites chunks with the same ids. For blue/green re-indexing, write to a new namespace and switch `PINECONE_NAMESPACE`.

### 4. Run the API and the app
```bash
# terminal 1 (backend/) — point DATABASE_URL at localhost:5433 for local runs
export ADMIN_EMAILS=you@company.com          # optional: this account becomes IT admin
uvicorn app.main:app --port 8000             # Swagger UI: http://localhost:8000/docs

# terminal 2 (frontend/)
npm install && npm run dev                   # http://localhost:3000
```

### 5. Test and evaluate
```bash
pytest backend/tests                                   # offline: unit + API tests (SQLite, fake agent)
python -X utf8 -m evals.try_agent "my VPN is down"     # one-off agent run with full trace
python -X utf8 -m evals.run_eval --name my-run         # full golden-set evaluation
```

**Full stack in Docker:** `docker compose up -d --build` (api, web, postgres, redis). The `api` and `web` images are defined but not yet verified end to end; see the roadmap.

---

## 10. API reference

All routes are under `/api/v1`. The interactive docs are at `/docs`.

| Method | Path | Description |
|---|---|---|
| `POST` | `/auth/register` · `/auth/login` | Create an account or sign in, returns a JWT |
| `GET` | `/auth/me` | Current user |
| `POST` | `/chat` | **Server-Sent Events:** `meta` (conversation id) → `status` per agent step → `answer` (content, route, citations, `suggest_ticket`) → `done` |
| `GET` | `/conversations` · `/conversations/{id}/messages` | History (owner only) |
| `POST` | `/messages/{id}/feedback` | 👍 / 👎 with an optional comment |
| `GET` | `/tickets/draft?conversation_id=` | Ticket pre-filled from the conversation |
| `POST` · `GET` | `/tickets` | Create a ticket (`NIT-00001`) and list your own. Admins can pass `?all=true` |
| `PATCH` | `/tickets/{id}` | Change a ticket's status (admin only) |

---

## 11. Configuration

| Variable | Purpose |
|---|---|
| `LLM_BASE_URL`, `LLM_API_KEY` | Any OpenAI-compatible endpoint |
| `LLM_MODEL_MAIN` / `LLM_MODEL_SMALL` | Answer model / routing and grading model |
| `PINECONE_API_KEY`, `PINECONE_INDEX`, `PINECONE_NAMESPACE` | Knowledge-base index (`northstar-it-kb`, `kb-v1`) |
| `KB_MIN_RERANK_SCORE` | Reranker gate before the LLM grader (default `0.35`) |
| `TAVILY_API_KEY`, `WEB_ALLOWED_DOMAINS` | Web fallback and its domain allow-list |
| `DATABASE_URL`, `REDIS_URL` | Persistence |
| `SECRET_KEY`, `ADMIN_EMAILS`, `AUTH_ALLOWED_DOMAINS` | Auth: JWT signing key, admin accounts, allowed sign-up domains |
| `CHAT_RATE_PER_MINUTE` | Per-user rate limit |
| `TICKET_PROVIDER`, `SLACK_WEBHOOK_URL` | Ticket backend and optional notification |
| `NEXT_PUBLIC_API_URL` | API URL used by the frontend (build-time) |

---

## 12. Repository layout

```
ResolveAI/
├── backend/
│   ├── app/
│   │   ├── ingestion/   # docx parser → issue-level chunker → Pinecone upsert
│   │   ├── retrieval/   # KB search + rerank, sanitized allow-listed web search
│   │   ├── agent/       # LangGraph graph + versioned prompts
│   │   ├── llm/         # OpenAI-compatible client (JSON mode, retries)
│   │   ├── api/         # FastAPI routes: auth, chat (SSE), tickets
│   │   ├── auth/        # AuthProvider (local; OIDC-ready)
│   │   ├── tickets/     # TicketProvider (Postgres; ITSM-ready)
│   │   └── models/      # SQLAlchemy tables
│   ├── evals/           # golden set (111 EN/FR items) + evaluation runner
│   └── tests/           # offline unit + API tests
├── frontend/            # Next.js chat app (EN/FR, citations, ticket panel)
├── plan/                # client-facing design docs, decisions, eval notes, status
├── Northstar_IT_Employee_Support_KB/   # client source documents
└── docker-compose.yml
```

The `plan/` folder is the engagement record:
- **Design:** architecture, ingestion, agent design, API, UX.
- **Operations:** ticketing, security, evaluation, deployment.
- **Project management:** roadmap and risks, model selection, and a one-page status (`12_project_status.md`).

---

## 13. Status, limitations and roadmap

**Done:** ingestion, agent, API, frontend, evaluation harness. **98% routing accuracy** in both languages.

**Known limitations, stated plainly:**
- **French web searches:** a French question is not always translated to English before the web search, which let one French "printer offline" question be answered from unrelated vendor docs. Fix planned: a dedicated translation step when the rewrite is still French.
- **Vague follow-ups:** a follow-up like *"fix that"* is not always rewritten with the conversation context. Fix planned: add the previous turn to the search query and give the web grader the conversation context.
- **Groq free tier:** about 200k tokens per model per day, roughly 100 questions. That's enough for development but not for a pilot.
- **Streaming:** answers stream progress steps, not tokens.
- **Admin UI:** admins manage tickets through the API, and an admin view in the UI is planned.

**Roadmap:**
1. Fix the two known agent issues and re-run the affected test items.
2. Admin ticket view (all tickets, requester, status workflow).
3. Verify the full Docker stack end to end, with CI running the offline tests and a nightly eval.
4. Hardening: Alembic migrations, a Redis-backed rate limit, structured logs and tracing, token streaming.
5. Model bake-off (Mistral Small, Qwen3 vs gpt-oss) on the golden set. Pass bar: at least 90% routing in **each** language and 0 leaks.
6. Pilot with a group of employees. Use feedback and escalation logs to find KB gaps, then integrate Zammad or GLPI.

---

## License

Apache License 2.0. See [LICENSE](LICENSE).

> Northstar IT is the client persona for this engagement. The KB documents in this repository are part of the case material.
