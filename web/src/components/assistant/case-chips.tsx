import type { Schema } from "~/api/client";
import { type Language, say, useLanguage } from "~/i18n";
import { type ASSISTANT_TEXTS, useAssistantTexts } from "~/i18n/assistant";
import { euro } from "~/lib/format";

type Case = Schema["Case"];
type Texts = (typeof ASSISTANT_TEXTS)["en"];
type Shown = keyof (typeof ASSISTANT_TEXTS)["en"]["correct"];
const SHOWN: Shown[] = ["product", "service", "destination", "value_eur", "net_weight_kg", "materials"];

/** "Germany" in the language of the page. An unknown code stays as it is. */
export function countryName(code: string, language: Language): string {
  return new Intl.DisplayNames([language], { type: "region", fallback: "code" }).of(code) ?? code;
}

function chipText(facts: Case, name: Shown, language: Language, texts: Texts): string {
  switch (name) {
    case "product":
      return (facts.product_name && say(facts.product_name, language)) || facts.product || "";
    case "service":
      return facts.service ? texts.services[facts.service] : "";
    case "destination":
      return facts.destination ? countryName(facts.destination, language) : "";
    case "value_eur":
      return facts.value_eur ? euro(facts.value_eur, language) : "";
    case "net_weight_kg":
      // An assumed weight only helps us to calculate. People would wonder where it comes from.
      return facts.net_weight_kg && facts.known_from?.net_weight_kg !== "assumed"
        ? `${facts.net_weight_kg} kg`
        : "";
    case "materials":
      return (facts.materials ?? []).map((material) => material.name).join(", ");
  }
}

/** The facts of the case. A tap prepares a sentence, so correcting a fact needs no form. */
export function CaseChips({ facts, onCorrect }: { facts: Case; onCorrect: (start: string) => void }) {
  const { language } = useLanguage();
  const texts = useAssistantTexts();
  const chips = SHOWN.map((name) => ({ name, value: chipText(facts, name, language, texts) })).filter(
    ({ value }) => value,
  );
  if (chips.length === 0) return null;
  return (
    <ul className="case" aria-label={texts.case}>
      {chips.map(({ name, value }) => {
        const isAssumed = facts.known_from?.[name] === "assumed";
        const label = isAssumed ? texts.assumed(value) : value;
        return (
          <li key={name}>
            <button
              type="button"
              className={isAssumed ? "assumed" : undefined}
              aria-label={texts.changeFact(label)}
              onClick={() => onCorrect(texts.correct[name])}
            >
              {label}
            </button>
          </li>
        );
      })}
    </ul>
  );
}
