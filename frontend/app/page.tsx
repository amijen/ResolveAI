"use client";

import { useCallback, useEffect, useState } from "react";
import { api, tokenStore, type User } from "@/lib/api";
import { detectLang, STRINGS, type Lang } from "@/lib/i18n";
import Login from "@/components/Login";
import ChatApp from "@/components/ChatApp";

export default function Page() {
  const [lang, setLang] = useState<Lang>("en");
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const saved = (() => { try { return localStorage.getItem("resolveai.lang"); } catch { return null; } })();
    setLang(saved === "fr" || saved === "en" ? saved : detectLang());
    if (!tokenStore.get()) { setReady(true); return; }
    api<User>("/auth/me").then(setUser).catch(() => tokenStore.clear()).finally(() => setReady(true));
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang;
    try { localStorage.setItem("resolveai.lang", lang); } catch { /* ignore */ }
  }, [lang]);

  const logout = useCallback(() => { tokenStore.clear(); setUser(null); }, []);
  const t = STRINGS[lang];

  if (!ready) return <div className="center muted" role="status">…</div>;
  if (!user) return <Login t={t} lang={lang} setLang={setLang} onAuth={setUser} />;
  return <ChatApp t={t} lang={lang} setLang={setLang} user={user} onLogout={logout} />;
}
