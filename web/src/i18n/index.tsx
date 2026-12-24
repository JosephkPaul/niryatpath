import { createContext, type ReactNode, use, useEffect, useMemo, useState } from "react";
import { en } from "./en";
import { hi } from "./hi";
import { ta } from "./ta";

/** Each language under its own name, because people look for the script that they can read. */
export const LANGUAGES = { en: "English", hi: "हिन्दी", ta: "தமிழ்" } as const;
export type Language = keyof typeof LANGUAGES;

/** The shape of the English texts. A missing translation is a compile error. */
export type Texts = typeof en;

const TEXTS: Record<Language, Texts> = { en, hi, ta };
const KEY = "niryat-language";

interface LanguageState {
  language: Language;
  t: Texts;
  setLanguage: (language: Language) => void;
}

const LanguageContext = createContext<LanguageState | null>(null);

function isLanguage(value: string | null | undefined): value is Language {
  return typeof value === "string" && Object.hasOwn(LANGUAGES, value);
}

/** The choice of the last visit, else the language of the browser ("ta-IN" is Tamil), else English. */
function firstLanguage(): Language {
  const saved = localStorage.getItem(KEY);
  if (isLanguage(saved)) return saved;
  const [browser] = navigator.language.toLowerCase().split("-");
  return isLanguage(browser) ? browser : "en";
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

/** A text of the API in the language of the page. Until somebody has translated it, people get the English one. */
export function say(text: { en: string; hi?: string; ta?: string }, language: Language): string {
  return text[language] || text.en;
}

type WithTranslations<K extends string> = Record<K, string> & {
  [Field in `${K}_${"hi" | "ta"}`]?: string | null;
};

/** Many objects of the API carry the translations beside the English field: `label`, `label_hi`, `label_ta`. */
export function sayField<K extends string>(
  item: WithTranslations<NoInfer<K>>,
  field: K,
  language: Language,
): string {
  const texts = item as Record<string, string | null | undefined>;
  return texts[`${field}_${language}`] || item[field];
}

/** Everyday products have a name in every language. The rest of the tariff exists only in English. */
export function nameOf(product: WithTranslations<"name">, language: Language): string {
  return sayField(product, "name", language);
}
