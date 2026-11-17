"use client";

import type { Lang, Strings } from "@/lib/i18n";

export default function LangSwitch({ lang, setLang, t }: { lang: Lang; setLang: (l: Lang) => void; t: Strings }) {
  return (
    <div className="seg" role="group" aria-label={t.language}>
      {(["en", "fr"] as const).map((l) => (
        <button key={l} type="button" aria-pressed={lang === l} className={lang === l ? "on" : ""} onClick={() => setLang(l)}>
          {l.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
