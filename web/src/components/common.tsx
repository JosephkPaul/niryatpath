import type { UseQueryResult } from "@tanstack/react-query";
import { type ComponentProps, type ReactNode, useId } from "react";
import { Link } from "react-router";
import { ApiError } from "~/api/client";
import { useLanguage } from "~/i18n";
import type { Facts } from "~/lib/facts";

/** One readable column with a title, as in the conversation. */
export function Page({ title, lead, children }: { title: string; lead?: ReactNode; children: ReactNode }) {
  return (
    <div className="column">
      <title>{`${title} – NiryatPath`}</title>
      <header>
        <h1>{title}</h1>
        {lead && <p className="muted">{lead}</p>}
      </header>
      {children}
    </div>
  );
}

export function ErrorNote({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const { t } = useLanguage();
  const fields = error instanceof ApiError ? error.fields : [];
  return (
    <div className="error" role="alert">
      <p>{error.message}</p>
      {fields.length > 0 && (
        <ul>
          {fields.map(({ field, message }) => (
            <li key={field + message}>
              {field.replaceAll("_", " ")}: {message}
            </li>
          ))}
        </ul>
      )}
      {onRetry && (
        <button type="button" onClick={onRetry}>
          {t.tryAgain}
        </button>
      )}
    </div>
  );
}

export function Loading() {
  const { t } = useLanguage();
  return (
    <p className="muted" role="status">
      {t.loading}
    </p>
  );
}

/** Loading, error and data in one place, so that no page forgets one of them. */
export function Loaded<T>({
  query,
  children,
}: {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined) {
    return <div className={query.isPlaceholderData ? "stale" : undefined}>{children(query.data)}</div>;
  }
  if (query.error) return <ErrorNote error={query.error} onRetry={() => void query.refetch()} />;
  return <Loading />;
}

/** A result as in the conversation: a quiet title, and what matters large. */
export function Card({ title, id, children }: { title: string; id?: string; children: ReactNode }) {
  return (
    <section className="result-card" id={id}>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

interface Side {
  label: string;
  value: string;
}

export function FromTo({ from, to }: { from: Side; to: Side }) {
  return (
    <dl className="from-to">
      <div>
        <dt>{from.label}</dt>
        <dd>{from.value}</dd>
      </div>
      <div className="now">
        <dt>{to.label}</dt>
        <dd>{to.value}</dd>
      </div>
    </dl>
  );
}

/** What few people need, folded under one line. */
export function Fold({
  title,
  isOpen = false,
  children,
}: {
  title: ReactNode;
  isOpen?: boolean;
  children: ReactNode;
}) {
  return (
    <details open={isOpen}>
      <summary>{title}</summary>
      <div>{children}</div>
    </details>
  );
}

/**
 * Opens the conversation about a product. With `words` it starts at once. The facts travel along, so that the
 * assistant does not ask for something that this page knows already.
 */
export function AskLink({
  facts = {},
  words,
  isMain = false,
  children,
}: {
  facts?: Facts;
  words?: string;
  isMain?: boolean;
  children: ReactNode;
}) {
  const search = new URLSearchParams();
  if (facts.hs_code) search.set("code", facts.hs_code);
  if (words) search.set("ask", words);
  return (
    <Link
      to={{ pathname: "/", search: search.toString() }}
      state={words ? { send: true, facts } : null}
      className={isMain ? "primary" : undefined}
    >
      {children}
    </Link>
  );
}

/** One question with its reason, as in the conversation. */
export function Question({ title, why, children }: { title: string; why?: string; children: ReactNode }) {
  return (
    <section className="question">
      <h2>{title}</h2>
      {why && <p className="muted">{why}</p>}
      {children}
    </section>
  );
}

type FieldProps = { label: string; hint?: string } & ComponentProps<"input">;

export function Field({ label, hint, ...input }: FieldProps) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...input} />
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

/** Numbers stay text while people type. `inputMode` opens the number keys on a phone. */
export function NumberField(props: FieldProps) {
  return <Field inputMode="decimal" autoComplete="off" pattern="[0-9,]*[.]?[0-9]*" {...props} />;
}

type SelectProps<V extends string> = {
  label: string;
  value: V;
  options: readonly { value: V; label: string }[];
  onChange: (value: V) => void;
};

export function Select<V extends string>({ label, value, options, onChange }: SelectProps<V>) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} onChange={(event) => onChange(event.target.value as V)}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </div>
  );
}

export function Checkbox({ label, ...input }: { label: ReactNode } & ComponentProps<"input">) {
  return (
    <label className="checkbox">
      <input type="checkbox" {...input} />
      <span>{label}</span>
    </label>
  );
}

type Verdict = "QUALIFIES" | "NEEDS_REVIEW" | "DOES_NOT_QUALIFY";
const TONE = {
  QUALIFIES: "good",
  PASS: "good",
  NEEDS_REVIEW: "warning",
  REVIEW: "warning",
  DOES_NOT_QUALIFY: "bad",
  FAIL: "bad",
} as const;
const SIGN = { good: "✓", warning: "?", bad: "✕" } as const;

/** Always a sign and a text, never only a color. */
function VerdictText({ verdict }: { verdict: Verdict }) {
  const { t } = useLanguage();
  return (
    <>
      <span aria-hidden="true">{SIGN[TONE[verdict]]}</span> {t.origin.verdict[verdict]}
    </>
  );
}

export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  return (
    <span className={`badge ${TONE[verdict]}`}>
      <VerdictText verdict={verdict} />
    </span>
  );
}

/** The verdict as the most important line of a card. */
export function BigVerdict({ verdict }: { verdict: Verdict }) {
  return (
    <p className={`big ${TONE[verdict]}`}>
      <VerdictText verdict={verdict} />
    </p>
  );
}

export function Sign({ outcome }: { outcome: "PASS" | "REVIEW" | "FAIL" }) {
  const { t } = useLanguage();
  const tone = TONE[outcome];
  const label = { good: t.yes, warning: t.origin.verdict.NEEDS_REVIEW, bad: t.no }[tone];
  return (
    <span className={`sign ${tone}`} role="img" aria-label={label}>
      {SIGN[tone]}
    </span>
  );
}
