export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type User = { id: string; email: string; name: string; role: string; lang: string };
export type Citation = { n: number; type: "kb" | "web"; label: string; url?: string; doc_id?: string; section?: string };
export type Msg = {
  id: string;
  role: "user" | "assistant";
  content: string;
  source_type?: string | null;
  citations?: Citation[];
  suggest_ticket?: boolean;
  rating?: 1 | -1;
};
export type Conv = { id: string; title: string };
export type Ticket = {
  id: number; ref: string; subject: string; description: string; category: string;
  priority: string; status: string; created_at: string;
};
export type TicketDraft = { subject: string; description: string; category: string; priority: string; conversation_id: string | null };

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

const TOKEN_KEY = "resolveai.token";
export const tokenStore = {
  get: () => { try { return localStorage.getItem(TOKEN_KEY); } catch { return null; } },
  set: (t: string) => { try { localStorage.setItem(TOKEN_KEY, t); } catch { /* ignore */ } },
  clear: () => { try { localStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ } },
};

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = tokenStore.get();
  const res = await fetch(`${API}/api/v1${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init.headers ?? {}),
    },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* ignore */ }
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json() as Promise<T>;
}

export type ChatEvent =
  | { event: "meta"; data: { conversation_id: string } }
  | { event: "status"; data: { step: string } }
  | { event: "answer"; data: { message_id: string; content: string; source_type: string; citations: Citation[]; suggest_ticket: boolean; lang: string } }
  | { event: "done"; data: Record<string, never> };

/** POST /chat and yield parsed Server-Sent Events. */
export async function* chatStream(message: string, conversationId: string | null, signal?: AbortSignal): AsyncGenerator<ChatEvent> {
  const token = tokenStore.get();
  const res = await fetch(`${API}/api/v1/chat`, {
    method: "POST",
    signal,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({ message, conversation_id: conversationId }),
  });
  if (!res.ok || !res.body) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* ignore */ }
    throw new ApiError(res.status, String(detail));
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i);
      buf = buf.slice(i + 2);
      const ev = /^event: (.*)$/m.exec(block)?.[1];
      const data = /^data: (.*)$/m.exec(block)?.[1];
      if (ev && data) yield { event: ev, data: JSON.parse(data) } as ChatEvent;
    }
  }
}
