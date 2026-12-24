import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useEffect, useRef } from "react";
import type { Schema } from "~/api/client";
import { queries } from "~/api/queries";
import { Field, NumberField } from "~/components/common";
import { type Language, say, useLanguage } from "~/i18n";
import { ASSISTANT_TEXTS, type FactName, useAssistantTexts } from "~/i18n/assistant";
import { day, euro, hsCode, percent, toNumber } from "~/lib/format";
import { countryName } from "./case-chips";
import type { ShownDocument } from "./use-document";

type Facts = Schema["CaseFacts"];
const NAMES = Object.keys(ASSISTANT_TEXTS.en.facts) as FactName[];
const NUMBERS: readonly FactName[] = ["value_eur", "net_weight_kg", "foreign_share_pct"];
/** What the API accepts, so that a typing error shows up at the field and not as an error of the server. */
const PATTERNS: Partial<Record<FactName, string>> = { hs_code: "[0-9 ]{6,13}", iec: "[A-Z0-9]{10}" };

function factText(facts: Facts, name: FactName, language: Language): string {
  const value = facts[name];
  if (value === null || value === undefined || value === "") return "";
  switch (name) {
    case "hs_code":
      return hsCode(String(value));
    case "destination":
      return countryName(String(value), language);
    case "value_eur":
      return euro(Number(value), language, 2);
    case "net_weight_kg":
      return `${value} kg`;
    case "foreign_share_pct":
      return percent(Number(value));
    case "invoice_date":
      return day(String(value), language);
    case "materials":
      return (facts.materials ?? []).map((material) => material.name).join(", ");
    default:
      return String(value);
  }
}

/** The facts with what the user corrected. An empty field takes a wrong fact away. */
export function corrected(facts: Facts, form: FormData, names: readonly FactName[]): Facts {
  const text = (key: string) => String(form.get(key) ?? "").trim();
  const changes = names.map((name) => {
    if (name === "materials") {
      const materials = (facts.materials ?? []).map((item, index) => ({
        ...item,
        name: text(`${name}-${index}`),
      }));
      return [name, materials.filter((item) => item.name)];
    }
    if (NUMBERS.includes(name)) return [name, toNumber(text(name)) ?? null];
    if (name === "invoice_date") return [name, text(name) || null];
    return [name, name === "hs_code" ? text(name).replaceAll(" ", "") : text(name)];
  });
  return { ...facts, ...Object.fromEntries(changes) };
}

interface Props {
  document: ShownDocument;
  onUse: (facts: Facts, title: string) => void;
  onDiscard: () => void;
}

export function ReadingCard({ document, onUse, onDiscard }: Props) {
  const texts = useAssistantTexts().file;
  const { name, reading } = document;
  const card = useRef<HTMLElement>(null);
  // It appears above the input, where nobody looks who has just chosen a file.
  // biome-ignore lint/correctness/useExhaustiveDependencies: again when the result is there
  useEffect(() => card.current?.focus(), [reading]);
  return (
    <section className="panel reading" ref={card} tabIndex={-1} aria-label={texts.title}>
      {reading ? (
        <Result reading={reading} name={name} onUse={onUse} onDiscard={onDiscard} />
      ) : (
        <div className="reading-wait">
          <p role="status" className="thinking">
            {texts.reading(name)}
          </p>
          <button type="button" className="quiet" onClick={onDiscard}>
            {texts.discard}
          </button>
        </div>
      )}
    </section>
  );
}

function Result({
  reading,
  name: file,
  onUse,
  onDiscard,
}: Omit<Props, "document"> & { reading: Schema["DocumentReading"]; name: string }) {
  const { language } = useLanguage();
  const all = useAssistantTexts();
  const texts = all.file;
  const { facts } = reading;
  const title = say(reading.title, language);
  const unsure = NAMES.filter((name) => reading.to_confirm?.includes(name));
  const sure = NAMES.filter((name) => !unsure.includes(name) && factText(facts, name, language));

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onUse(corrected(facts, new FormData(event.currentTarget), unsure), title);
  }

  return (
    <form onSubmit={onSubmit}>
      <h2>{texts.title}</h2>
      <p>
        {title} <small>{file}</small>
      </p>
      {sure.length > 0 && (
        <dl>
          {sure.map((name) => (
            <div key={name}>
              <dt>{all.facts[name]}</dt>
              <dd>{factText(facts, name, language)}</dd>
            </div>
          ))}
        </dl>
      )}
      {unsure.length > 0 && (
        <fieldset>
          <legend>{texts.confirm}</legend>
          <div className="fields">
            {unsure.map((name) => (
              <FactInput key={name} name={name} facts={facts} />
            ))}
          </div>
        </fieldset>
      )}
      {sure.length + unsure.length === 0 && <p className="note">{texts.nothing}</p>}
      {reading.text && (
        <details>
          <summary>{texts.text}</summary>
          <p className="document-text">{reading.text}</p>
        </details>
      )}
      <div className="buttons">
        {sure.length + unsure.length > 0 && (
          <button type="submit" className="primary">
            {texts.use}
          </button>
        )}
        <button type="button" className="quiet" onClick={onDiscard}>
          {texts.discard}
        </button>
      </div>
    </form>
  );
}

function FactInput({ name, facts }: { name: FactName; facts: Facts }) {
  const label = useAssistantTexts().facts[name];
  const value = String(facts[name] ?? "");
  if (name === "destination") return <CountryInput label={label} value={value} />;
  if (name === "materials") {
    return (facts.materials ?? []).map((material, index) => (
      <Field
        key={material.name}
        label={`${label} ${index + 1}`}
        name={`materials-${index}`}
        defaultValue={material.name}
        maxLength={200}
      />
    ));
  }
  if (NUMBERS.includes(name)) return <NumberField label={label} name={name} defaultValue={value} />;
  return (
    <Field
      label={label}
      name={name}
      type={name === "invoice_date" ? "date" : "text"}
      defaultValue={name === "hs_code" ? hsCode(value) : value}
      pattern={PATTERNS[name]}
      maxLength={400}
    />
  );
}

function CountryInput({ label, value }: { label: string; value: string }) {
  const { language } = useLanguage();
  const { data = [] } = useQuery(queries.countries());
  const codes = data.map((country) => country.code);
  // The list may still be on its way, and the country of the document must not get lost.
  const options = value && !codes.includes(value) ? [value, ...codes] : codes;
  return (
    <div className="field">
      <label htmlFor="document-destination">{label}</label>
      <select id="document-destination" name="destination" defaultValue={value}>
        <option value="">–</option>
        {options.map((code) => (
          <option key={code} value={code}>
            {countryName(code, language)}
          </option>
        ))}
      </select>
    </div>
  );
}
