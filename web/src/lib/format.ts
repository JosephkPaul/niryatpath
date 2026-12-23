import type { Language } from "~/i18n";

/** Western digits in all languages, because invoices and customs forms use them. */
const LOCALE: Record<Language, string> = { en: "en-GB", hi: "hi-IN-u-nu-latn", ta: "ta-IN-u-nu-latn" };

export function euro(amount: number, language: Language, digits = 0): string {
  return new Intl.NumberFormat(LOCALE[language], {
    style: "currency",
    currency: "EUR",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(amount);
}

/** €67.3 million, or €6.73 करोड़ in Hindi. */
export function euroShort(amount: number, language: Language): string {
  if (Math.abs(amount) < 100_000) return euro(amount, language);
  const text = new Intl.NumberFormat(LOCALE[language], {
    notation: "compact",
    compactDisplay: "long",
    maximumSignificantDigits: 3,
  }).format(amount);
  return `€${text}`;
}

export function kilograms(amount: number, language: Language): string {
  return `${new Intl.NumberFormat(LOCALE[language], { maximumFractionDigits: 1 }).format(amount)} kg`;
}

/** For duty rates, which the API gives in percent: 9.6 becomes "9.6 %". */
export function percent(value: number): string {
  return `${Number(value.toFixed(2))} %`;
}

/** For shares and growth, which the API gives as fractions: 0.1002 becomes "10.0 %". */
export function share(fraction: number): string {
  return `${(fraction * 100).toFixed(1)} %`;
}

export function change(fraction: number): string {
  return `${fraction >= 0 ? "+" : "−"}${(Math.abs(fraction) * 100).toFixed(1)} %`;
}

export function day(iso: string, language: Language): string {
  return new Intl.DateTimeFormat(LOCALE[language], {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(iso));
}

/** 610910 becomes "6109 10", and 61091000 becomes "6109 10 00". */
export function hsCode(code: string): string {
  return [code.slice(0, 4), code.slice(4, 6), code.slice(6, 8), code.slice(8, 10)].filter(Boolean).join(" ");
}

/** "1,200.50" becomes 1200.5. An empty or unusable text becomes undefined. */
export function toNumber(text: string): number | undefined {
  const value = Number(text.replaceAll(",", "").trim());
  return text.trim() !== "" && Number.isFinite(value) ? value : undefined;
}
