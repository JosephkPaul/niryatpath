import type { UseQueryResult } from "@tanstack/react-query";
import { type ComponentProps, type ReactNode, useId } from "react";
import { ApiError } from "~/api/client";
import { useLanguage } from "~/i18n";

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

/** Loading, error and data in one place, so that no page forgets one of them. */
export function Loaded<T>({
  query,
  children,
}: {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
}) {
  const { t } = useLanguage();
  if (query.data !== undefined) {
    return <div className={query.isPlaceholderData ? "stale" : undefined}>{children(query.data)}</div>;
  }
  if (query.error) return <ErrorNote error={query.error} onRetry={() => void query.refetch()} />;
  return (
    <p className="muted" role="status">
      {t.loading}
    </p>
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
export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  const { t } = useLanguage();
  const tone = TONE[verdict];
  return (
    <span className={`badge ${tone}`}>
      <span aria-hidden="true">{SIGN[tone]}</span> {t.origin.verdict[verdict]}
    </span>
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
