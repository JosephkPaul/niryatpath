import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type KeyboardEvent, useEffect, useId, useState } from "react";
import { queries } from "~/api/queries";
import { nameOf, useLanguage } from "~/i18n";
import { hsCode } from "~/lib/format";
import { ErrorNote } from "./common";

function useDebounced<T>(value: T, milliseconds: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), milliseconds);
    return () => clearTimeout(timer);
  }, [value, milliseconds]);
  return settled;
}

interface Props {
  onSelect: (hs6: string) => void;
  label?: string;
  autoFocus?: boolean;
}

/** A combobox as described in the ARIA patterns: arrow keys move, Enter selects, Escape closes. */
export function ProductSearch({ onSelect, label, autoFocus = false }: Props) {
  const { t, language } = useLanguage();
  const id = useId();
  const [text, setText] = useState("");
  const [active, setActive] = useState(0);
  const [isOpen, setIsOpen] = useState(false);
  const wanted = useDebounced(text.trim(), 200);
  const {
    data = [],
    error,
    isFetched,
  } = useQuery({ ...queries.search(wanted), placeholderData: keepPreviousData });
  const showList = isOpen && text.trim().length >= 2;
  const options = showList ? data : [];

  function choose(index: number) {
    const product = options[index];
    if (!product) return;
    setIsOpen(false);
    setText("");
    onSelect(product.hs6);
  }

  function onKeyDown(event: KeyboardEvent) {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step && options.length > 0) {
      event.preventDefault();
      setActive((active + step + options.length) % options.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      choose(active);
    } else if (event.key === "Escape") setIsOpen(false);
  }

  return (
    <div className="search">
      <label htmlFor={id}>{label ?? t.search.label}</label>
      <input
        id={id}
        type="search"
        role="combobox"
        aria-expanded={options.length > 0}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={options.length > 0 ? `${id}-${active}` : undefined}
        autoComplete="off"
        // biome-ignore lint/a11y/noAutofocus: only used where the search is the single purpose of the page
        autoFocus={autoFocus}
        placeholder={t.search.placeholder}
        value={text}
        onChange={(event) => {
          setText(event.target.value);
          setActive(0);
          setIsOpen(true);
        }}
        onFocus={() => setIsOpen(true)}
        onBlur={() => setIsOpen(false)}
        onKeyDown={onKeyDown}
      />
      <div
        id={`${id}-list`}
        role="listbox"
        aria-label={t.search.label}
        className="options"
        hidden={options.length === 0}
      >
        {options.map((product, index) => (
          // The keyboard works through the input, which keeps the focus.
          // biome-ignore lint/a11y/useKeyWithClickEvents: see above
          // biome-ignore lint/a11y/useFocusableInteractive: see above
          <div
            key={product.hs6}
            id={`${id}-${index}`}
            role="option"
            aria-selected={index === active}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => choose(index)}
          >
            <strong>{nameOf(product, language)}</strong>
            <span>
              HS {hsCode(product.hs6)} · {product.sector}
            </span>
          </div>
        ))}
      </div>
      {showList && isFetched && data.length === 0 && wanted === text.trim() && !error && (
        <p className="muted">{t.search.none}</p>
      )}
      {error && <ErrorNote error={error} />}
    </div>
  );
}
