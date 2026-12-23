/** The facts that a page calculates with, as in the conversation. A tap on one opens the field that changes it. */

import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { Schema } from "~/api/client";
import { queries } from "~/api/queries";
import { type Language, useLanguage } from "~/i18n";
import { useAssistantTexts } from "~/i18n/assistant";
import { lineNames } from "~/lib/duty";
import type { Facts, Shipment } from "~/lib/facts";
import { euro, hsCode, kilograms, toNumber } from "~/lib/format";
import { countryName } from "./assistant/case-chips";
import { NumberField, Question, Select } from "./common";

type Line = Schema["LineInfo"];
type OnChange = (update: Facts) => void;

/** More than these are quicker to find in a list. */
const MOST_CHOICES = 6;

export function FactRow({ children }: { children: ReactNode }) {
  const { t } = useLanguage();
  return (
    <div className="facts">
      <p className="muted">{t.facts.title}</p>
      <ul className="case">{children}</ul>
    </div>
  );
}

function Fact({ value, isAssumed, children }: { value: string; isAssumed?: boolean; children: ReactNode }) {
  const texts = useAssistantTexts();
  const [isOpen, setIsOpen] = useState(false);
  const item = useRef<HTMLLIElement>(null);
  const isByKeyboard = useRef(false);
  const label = isAssumed ? texts.assumed(value) : value;

  // The keyboard goes on in the field, and after Enter or Escape on the chip again.
  useEffect(() => {
    if (isOpen || isByKeyboard.current)
      item.current?.querySelector<HTMLElement>("input, select, button")?.focus();
    if (isOpen) item.current?.querySelector("input")?.select();
    isByKeyboard.current = false;
  }, [isOpen]);

  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== "Enter" && event.key !== "Escape") return;
    isByKeyboard.current = true;
    setIsOpen(false);
  }

  if (!isOpen) {
    return (
      <li ref={item}>
        <button
          type="button"
          className={isAssumed ? "assumed" : undefined}
          aria-label={texts.changeFact(label)}
          onClick={() => setIsOpen(true)}
        >
          {label}
        </button>
      </li>
    );
  }
  return (
    // biome-ignore lint/a11y/noNoninteractiveElementInteractions: only closes the field that has the focus
    <li
      ref={item}
      onKeyDown={onKeyDown}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setIsOpen(false);
      }}
    >
      {children}
    </li>
  );
}

/** Keeps the text while people type, and reports each number that it can read. */
function AmountField({
  label,
  amount,
  onChange,
}: {
  label: string;
  amount: number;
  onChange: (amount: number) => void;
}) {
  const [text, setText] = useState(amount.toLocaleString("en-GB"));
  return (
    <NumberField
      label={label}
      value={text}
      onChange={(event) => {
        setText(event.target.value);
        const number = toNumber(event.target.value);
        if (number) onChange(number);
      }}
    />
  );
}

export function ValueFact({ shipment, onChange }: { shipment: Shipment; onChange: OnChange }) {
  const { t, language } = useLanguage();
  return (
    <Fact value={euro(shipment.value, language)} isAssumed={shipment.isAssumed.value}>
      <AmountField
        label={t.facts.value}
        amount={shipment.value}
        onChange={(value_eur) => onChange({ value_eur })}
      />
    </Fact>
  );
}

export function WeightFact({ shipment, onChange }: { shipment: Shipment; onChange: OnChange }) {
  const { t, language } = useLanguage();
  if (shipment.weight === null) return null;
  return (
    <Fact value={kilograms(shipment.weight, language)} isAssumed={shipment.isAssumed.weight}>
      <AmountField
        label={t.facts.weight}
        amount={shipment.weight}
        onChange={(net_weight_kg) => onChange({ net_weight_kg })}
      />
    </Fact>
  );
}

/** The countries of the EU by their names in the language of the page. */
function useCountries(language: Language) {
  const { data = [] } = useQuery(queries.countries());
  return data
    .map(({ code }) => ({ value: code, label: countryName(code, language) }))
    .sort((a, b) => a.label.localeCompare(b.label, language));
}

export function CountryFact({ shipment, onChange }: { shipment: Shipment; onChange: OnChange }) {
  const { t, language } = useLanguage();
  const countries = useCountries(language);
  return (
    <Fact value={countryName(shipment.destination, language)} isAssumed={shipment.isAssumed.destination}>
      <Select
        label={t.facts.country}
        value={shipment.destination}
        options={countries}
        onChange={(destination) => onChange({ destination })}
      />
    </Fact>
  );
}

/** Only for a product with several tariff lines. One line needs no choice. */
export function LineFact({
  lines,
  line,
  onChange,
}: {
  lines: Line[];
  line: Line;
  onChange: OnChange;
}) {
  const { t } = useLanguage();
  if (lines.length < 2) return null;
  const names = lineNames(lines);
  return (
    <Fact value={names[lines.indexOf(line)] ?? hsCode(line.code)}>
      <LineSelect lines={lines} label={t.facts.line} value={line.code} onChange={onChange} />
    </Fact>
  );
}

function LineSelect({
  lines,
  label,
  value,
  onChange,
}: {
  lines: Line[];
  label: string;
  value: string;
  onChange: OnChange;
}) {
  const { t } = useLanguage();
  const names = lineNames(lines);
  const options = lines.map((line, index) => ({
    value: line.code,
    label: `${names[index]} (${hsCode(line.code)})`,
  }));
  return (
    <Select
      label={label}
      value={value}
      options={value ? options : [{ value: "", label: t.facts.choose }, ...options]}
      onChange={(hs_code) => onChange({ hs_code })}
    />
  );
}

/** Asked only if the lines do not all pay the same duty. */
export function LineQuestion({ lines, onChange }: { lines: Line[]; onChange: OnChange }) {
  const { t } = useLanguage();
  const names = lineNames(lines);
  return (
    <Question title={t.facts.whichLine} why={t.facts.whichLineWhy}>
      {lines.length > MOST_CHOICES ? (
        <LineSelect lines={lines} label={t.facts.line} value="" onChange={onChange} />
      ) : (
        <div className="choices">
          {lines.map((line, index) => (
            <button key={line.code} type="button" onClick={() => onChange({ hs_code: line.code })}>
              {names[index]}
            </button>
          ))}
        </div>
      )}
    </Question>
  );
}

/** Asked only if the duty goes by weight and nobody knows the usual price of the goods. */
export function WeightQuestion({ onChange }: { onChange: OnChange }) {
  const { t } = useLanguage();
  const [text, setText] = useState("");
  const weight = toNumber(text);
  return (
    <Question title={t.facts.howHeavy} why={t.facts.howHeavyWhy}>
      <form
        className="one-field"
        onSubmit={(event) => {
          event.preventDefault();
          if (weight) onChange({ net_weight_kg: weight });
        }}
      >
        <NumberField
          label={t.facts.weight}
          placeholder="1,000"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button type="submit" className="primary" disabled={!weight}>
          {t.next}
        </button>
      </form>
    </Question>
  );
}
