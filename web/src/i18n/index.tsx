import { createContext, type ReactNode, use, useEffect, useMemo, useState } from "react";
import { en } from "./en";
import { hi } from "./hi";

/** The shape of the English texts. A missing Hindi text is a compile error. */
export type Texts = typeof en;
export type Language = "en" | "hi";

const TEXTS: Record<Language, Texts> = { en, hi };
const KEY = "niryat-language";

interface LanguageState {
  language: Language;
  t: Texts;
  setLanguage: (language: Language) => void;
}

const LanguageContext = createContext<LanguageState | null>(null);

function firstLanguage(): Language {
  const saved = localStorage.getItem(KEY);
  if (saved === "en" || saved === "hi") return saved;
  return navigator.language.startsWith("hi") ? "hi" : "en";
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(firstLanguage);
  useEffect(() => {
    document.documentElement.lang = language;
    localStorage.setItem(KEY, language);
  }, [language]);
  const state = useMemo(() => ({ language, t: TEXTS[language], setLanguage }), [language]);
  return <LanguageContext value={state}>{children}</LanguageContext>;
}

export function useLanguage(): LanguageState {
  const state = use(LanguageContext);
  if (!state) throw new Error("useLanguage needs a LanguageProvider");
  return state;
}

/** Product names exist in both languages for everyday products, and only in English for the rest. */
export function nameOf(product: { name: string; name_hi: string }, language: Language): string {
  return (language === "hi" && product.name_hi) || product.name;
}
