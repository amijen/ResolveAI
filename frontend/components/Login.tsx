"use client";

import { useState } from "react";
import { api, ApiError, tokenStore, type User } from "@/lib/api";
import type { Lang, Strings } from "@/lib/i18n";
import LangSwitch from "./LangSwitch";

export default function Login({ t, lang, setLang, onAuth }: {
  t: Strings; lang: Lang; setLang: (l: Lang) => void; onAuth: (u: User) => void;
}) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setErr(""); setBusy(true);
    try {
      const body = mode === "login" ? { email, password } : { email, name, password, lang };
      const r = await api<{ access_token: string; user: User }>(`/auth/${mode}`, { method: "POST", body: JSON.stringify(body) });
      tokenStore.set(r.access_token);
      onAuth(r.user);
    } catch (e2) {
      const s = e2 instanceof ApiError ? e2.status : 0;
      setErr(s === 401 ? t.errLogin : s === 409 ? t.errExists : s === 403 ? t.errDomain : t.errGeneric);
    } finally { setBusy(false); }
  }

  return (
    <main className="login">
      <div className="login-lang"><LangSwitch lang={lang} setLang={setLang} t={t} /></div>
      <form className="card login-card" onSubmit={submit}>
        <div className="logo" aria-hidden>R</div>
        <h1>{t.appName}</h1>
        <p className="muted">{t.tagline}</p>
        {mode === "register" && (
          <label>{t.name}<input value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} autoComplete="name" /></label>
        )}
        <label>{t.email}<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" /></label>
        <label>{t.password}<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={mode === "register" ? 8 : 1} autoComplete={mode === "login" ? "current-password" : "new-password"} /></label>
        {err && <p className="error" role="alert">{err}</p>}
        <button className="btn primary" disabled={busy}>{mode === "login" ? t.login : t.register}</button>
        <button type="button" className="link" onClick={() => { setMode(mode === "login" ? "register" : "login"); setErr(""); }}>
          {mode === "login" ? t.noAccount : t.haveAccount}
        </button>
      </form>
    </main>
  );
}
