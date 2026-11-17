"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import type { Msg } from "@/lib/api";
import type { Strings } from "@/lib/i18n";
import { TicketIcon } from "./icons";

function CodeBlock({ children, t }: { children: React.ReactNode; t: Strings }) {
  const [done, setDone] = useState(false);
  const text = extractText(children);
  return (
    <div className="codeblock">
      <button type="button" className="copy" onClick={async () => {
        try { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); } catch { /* ignore */ }
      }}>{done ? t.copied : t.copy}</button>
      <pre>{children}</pre>
    </div>
  );
}

function extractText(n: React.ReactNode): string {
  if (typeof n === "string") return n;
  if (Array.isArray(n)) return n.map(extractText).join("");
  if (n && typeof n === "object" && "props" in n) return extractText((n as { props: { children?: React.ReactNode } }).props.children);
  return "";
}

export default function MessageView({ m, t, onRate, onTicket }: {
  m: Msg; t: Strings; onRate: (id: string, r: 1 | -1) => void; onTicket: () => void;
}) {
  if (m.role === "user") return <div className="msg user"><div className="bubble">{m.content}</div></div>;
  const web = m.source_type === "web";
  return (
    <div className="msg bot">
      <div className="avatar" aria-hidden>R</div>
      <div className="bubble">
        <ReactMarkdown
          components={{
            pre: ({ children }) => <CodeBlock t={t}>{children}</CodeBlock>,
            a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
          }}
        >{m.content}</ReactMarkdown>

        {!!m.citations?.length && (
          <ul className="cites" aria-label="Sources">
            {m.citations.map((c) => (
              <li key={c.n}>
                {c.type === "web" && c.url ? (
                  <a className="chip web" href={c.url} target="_blank" rel="noopener noreferrer">
                    [{c.n}] {c.label} <span className="badge">{t.sourceWeb}</span>
                  </a>
                ) : (
                  <span className="chip kb">[{c.n}] {c.label} <span className="badge">{t.sourceKb}</span></span>
                )}
              </li>
            ))}
          </ul>
        )}

        <div className="actions">
          {m.id && !m.id.startsWith("tmp") && m.source_type !== "chat" && (
            <>
              <button type="button" className={m.rating === 1 ? "on" : ""} aria-pressed={m.rating === 1} onClick={() => onRate(m.id, 1)} title={t.helpful}>👍</button>
              <button type="button" className={m.rating === -1 ? "on" : ""} aria-pressed={m.rating === -1} onClick={() => onRate(m.id, -1)} title={t.notHelpful}>👎</button>
            </>
          )}
          {(m.suggest_ticket || m.source_type === "none") && (
            <button type="button" className="btn small accent" onClick={onTicket}><TicketIcon /> {t.ticket}</button>
          )}
        </div>
        {web && null}
      </div>
    </div>
  );
}
