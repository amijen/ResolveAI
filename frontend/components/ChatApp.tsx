"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, chatStream, type Conv, type Msg, type User } from "@/lib/api";
import type { Lang, Strings } from "@/lib/i18n";
import LangSwitch from "./LangSwitch";
import MessageView from "./MessageView";
import TicketPanel from "./TicketPanel";
import { LogoutIcon, MenuIcon, PlusIcon, SendIcon, SunMoonIcon, TicketIcon } from "./icons";

export default function ChatApp({ t, lang, setLang, user, onLogout }: {
  t: Strings; lang: Lang; setLang: (l: Lang) => void; user: User; onLogout: () => void;
}) {
  const [convs, setConvs] = useState<Conv[]>([]);
  const [convId, setConvId] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState("");
  const [error, setError] = useState("");
  const [lastText, setLastText] = useState("");
  const [panel, setPanel] = useState<null | "new" | "list">(null);
  const [pulse, setPulse] = useState(false);
  const [security, setSecurity] = useState(false);
  const [sidebar, setSidebar] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const loadConvs = useCallback(() => { api<Conv[]>("/conversations").then(setConvs).catch(() => {}); }, []);
  useEffect(loadConvs, [loadConvs]);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [msgs, step]);
  useEffect(() => () => abortRef.current?.abort(), []);

  function toggleTheme() {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
  }

  function newChat() {
    abortRef.current?.abort();
    setConvId(null); setMsgs([]); setError(""); setPulse(false); setSecurity(false); setBusy(false); setStep(""); setSidebar(false);
  }

  async function openConv(id: string) {
    abortRef.current?.abort();
    setBusy(false); setStep(""); setError(""); setSidebar(false);
    try {
      const rows = await api<Msg[]>(`/conversations/${id}/messages`);
      setConvId(id); setMsgs(rows);
      setPulse(!!rows.at(-1)?.suggest_ticket || rows.at(-1)?.source_type === "none");
    } catch { setError(t.errGeneric); }
  }

  async function send(text: string, retry = false) {
    text = text.trim();
    if (!text || busy) return;
    setError(""); setLastText(text); setBusy(true); setStep("analyzing"); setPulse(false);
    if (!retry) { setMsgs((m) => [...m, { id: `tmp-${Date.now()}`, role: "user", content: text }]); setInput(""); }
    const ctl = new AbortController();
    abortRef.current = ctl;
    try {
      let cid = convId;
      for await (const ev of chatStream(text, convId, ctl.signal)) {
        if (ev.event === "meta") { cid = ev.data.conversation_id; setConvId(cid); }
        else if (ev.event === "status") setStep(ev.data.step);
        else if (ev.event === "answer") {
          const a = ev.data;
          setMsgs((m) => [...m, { id: a.message_id, role: "assistant", content: a.content, source_type: a.source_type,
            citations: a.citations, suggest_ticket: a.suggest_ticket }]);
          if (a.suggest_ticket || a.source_type === "none") setPulse(true);
          if (a.suggest_ticket && a.source_type !== "none") setSecurity(true);
        }
      }
      loadConvs();
    } catch (e) {
      if ((e as Error).name === "AbortError") return;
      setError(e instanceof ApiError && e.status === 429 ? t.errRate : e instanceof ApiError && e.status === 401 ? (onLogout(), "") : t.errStream);
    } finally { setBusy(false); setStep(""); }
  }

  async function rate(id: string, r: 1 | -1) {
    setMsgs((m) => m.map((x) => (x.id === id ? { ...x, rating: r } : x)));
    api(`/messages/${id}/feedback`, { method: "POST", body: JSON.stringify({ rating: r }) }).catch(() => {});
  }

  const empty = msgs.length === 0;
  return (
    <div className="app">
      <aside className={`side ${sidebar ? "open" : ""}`}>
        <button className="btn primary full" onClick={newChat}><PlusIcon /> {t.newChat}</button>
        <h2 className="side-title">{t.history}</h2>
        <ul className="convs">
          {convs.length === 0 && <li className="muted small">{t.noHistory}</li>}
          {convs.map((c) => (
            <li key={c.id}><button className={c.id === convId ? "on" : ""} onClick={() => openConv(c.id)} title={c.title}>{c.title || "…"}</button></li>
          ))}
        </ul>
        <div className="side-foot">
          <span className="user-avatar" aria-hidden>{(user.name || user.email).trim().charAt(0).toUpperCase()}</span>
          <div className="user-info">
            <strong title={user.name}>{user.name}</strong>
            <span className="muted small" title={user.email}>{user.email}</span>
            {user.role === "it_admin" && <span className="role-badge">{t.adminRole}</span>}
          </div>
          <button className="icon-btn" onClick={onLogout} aria-label={t.logout} title={t.logout}><LogoutIcon /></button>
        </div>
      </aside>
      {sidebar && <div className="scrim" onClick={() => setSidebar(false)} />}

      <section className="main">
        <header className="top">
          <button className="icon-btn menu" onClick={() => setSidebar(true)} aria-label={t.history}><MenuIcon /></button>
          <div className="brand"><span className="logo sm" aria-hidden>R</span><div><strong>{t.appName}</strong><span className="muted small tag">{t.tagline}</span></div></div>
          <div className="top-actions">
            <LangSwitch lang={lang} setLang={setLang} t={t} />
            <button className="icon-btn" onClick={toggleTheme} aria-label={t.theme} title={t.theme}><SunMoonIcon /></button>
            <button className={`icon-btn ticket ${pulse ? "pulse" : ""}`} onClick={() => setPanel("new")} aria-label={t.ticket} title={t.ticket}><TicketIcon /></button>
            <button className="btn small" onClick={() => setPanel("list")}>{t.myTickets}</button>
          </div>
        </header>

        <div className="scroll" aria-live="polite">
          {empty ? (
            <div className="welcome">
              <div className="logo lg" aria-hidden>R</div>
              <h1>{t.welcomeTitle}</h1>
              <p className="muted">{t.welcomeSub}</p>
              <div className="starters">
                {t.starters.map((s) => <button key={s} className="starter" onClick={() => send(s)}>{s}</button>)}
              </div>
            </div>
          ) : (
            <div className="thread">
              {msgs.map((m) => <MessageView key={m.id} m={m} t={t} onRate={rate} onTicket={() => setPanel("new")} />)}
              {busy && <div className="msg bot"><div className="avatar" aria-hidden>R</div><div className="bubble typing" role="status"><span className="dots" aria-hidden><i /><i /><i /></span> {t.steps[step] ?? t.steps.analyzing}</div></div>}
              {error && <p className="error center-text" role="alert">{error} {lastText && <button className="link" onClick={() => send(lastText, true)}>↻</button>}</p>}
              <div ref={endRef} />
            </div>
          )}
        </div>

        <form className="composer" onSubmit={(e) => { e.preventDefault(); send(input); }}>
          <textarea value={input} rows={1} maxLength={2000} placeholder={t.placeholder} aria-label={t.placeholder}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(input); } }} />
          <button className="btn primary" disabled={busy || !input.trim()} aria-label={t.send}><SendIcon /></button>
        </form>
      </section>

      {panel && <TicketPanel t={t} convId={convId} initialTab={panel} security={security} onClose={() => setPanel(null)} />}
    </div>
  );
}
