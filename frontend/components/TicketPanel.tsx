"use client";

import { useEffect, useState } from "react";
import { api, type Ticket, type TicketDraft } from "@/lib/api";
import type { Strings } from "@/lib/i18n";
import { CloseIcon } from "./icons";

const CATS = ["laptop", "vpn", "sso_mfa", "gcp", "github", "docker", "access_request", "security", "other"];
const PRIOS = ["low", "normal", "high", "urgent"];

export default function TicketPanel({ t, convId, initialTab, security, onClose }: {
  t: Strings; convId: string | null; initialTab: "new" | "list"; security: boolean; onClose: () => void;
}) {
  const [tab, setTab] = useState<"new" | "list">(initialTab);
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState(security ? "security" : "other");
  const [priority, setPriority] = useState(security ? "urgent" : "normal");
  const [created, setCreated] = useState<Ticket | null>(null);
  const [tickets, setTickets] = useState<Ticket[] | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!convId) return;
    api<TicketDraft>(`/tickets/draft?conversation_id=${convId}`).then((d) => {
      setSubject(d.subject); setDescription(d.description);
    }).catch(() => { /* blank form is fine */ });
  }, [convId]);

  useEffect(() => {
    if (tab === "list") api<Ticket[]>("/tickets").then(setTickets).catch(() => setErr(t.errGeneric));
  }, [tab, created, t.errGeneric]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setErr(""); setBusy(true);
    try {
      setCreated(await api<Ticket>("/tickets", {
        method: "POST",
        body: JSON.stringify({ subject, description, category, priority, conversation_id: convId }),
      }));
    } catch { setErr(t.errGeneric); } finally { setBusy(false); }
  }

  return (
    <div className="overlay" onClick={onClose}>
      <aside className="panel" role="dialog" aria-modal="true" aria-label={t.ticketTitle} onClick={(e) => e.stopPropagation()}>
        <header>
          <div className="tabs" role="tablist">
            <button role="tab" aria-selected={tab === "new"} className={tab === "new" ? "on" : ""} onClick={() => { setTab("new"); setCreated(null); }}>{t.ticketTitle}</button>
            <button role="tab" aria-selected={tab === "list"} className={tab === "list" ? "on" : ""} onClick={() => setTab("list")}>{t.myTickets}</button>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label={t.cancel}><CloseIcon /></button>
        </header>

        {tab === "new" && !created && (
          <form onSubmit={submit} className="form">
            {security && <p className="banner" role="alert">{t.securityBanner}</p>}
            <label>{t.subject}<input value={subject} onChange={(e) => setSubject(e.target.value)} required minLength={3} maxLength={200} /></label>
            <div className="row">
              <label>{t.category}
                <select value={category} onChange={(e) => setCategory(e.target.value)}>
                  {CATS.map((c) => <option key={c} value={c}>{t.cats[c]}</option>)}
                </select>
              </label>
              <label>{t.priority}
                <select value={priority} onChange={(e) => setPriority(e.target.value)}>
                  {PRIOS.map((p) => <option key={p} value={p}>{t.prio[p]}</option>)}
                </select>
              </label>
            </div>
            <label>{t.description}
              <textarea value={description} onChange={(e) => setDescription(e.target.value)} required minLength={3} maxLength={8000} rows={10} />
            </label>
            <p className="muted small">{t.descriptionHint}</p>
            {err && <p className="error" role="alert">{err}</p>}
            <button className="btn primary" disabled={busy}>{t.submit}</button>
          </form>
        )}

        {tab === "new" && created && (
          <div className="success" role="status">
            <div className="check" aria-hidden>✓</div>
            <h2>{t.ticketCreated}</h2>
            <p>{t.ticketCreatedSub} <strong>{created.ref}</strong></p>
            <button className="btn" onClick={onClose}>{t.cancel}</button>
          </div>
        )}

        {tab === "list" && (
          <ul className="tlist">
            {tickets === null && !err && <li className="muted">…</li>}
            {tickets?.length === 0 && <li className="muted">{t.noTickets}</li>}
            {tickets?.map((k) => (
              <li key={k.id}>
                <div><strong>{k.ref}</strong> <span className={`pill ${k.status}`}>{t.status[k.status] ?? k.status}</span></div>
                <div>{k.subject}</div>
                <div className="muted small">{t.cats[k.category] ?? k.category} · {t.prio[k.priority] ?? k.priority} · {new Date(k.created_at).toLocaleDateString()}</div>
              </li>
            ))}
            {err && <li className="error">{err}</li>}
          </ul>
        )}
      </aside>
    </div>
  );
}
