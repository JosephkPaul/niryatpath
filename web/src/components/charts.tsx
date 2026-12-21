import type { ReactNode } from "react";

export interface Bar {
  key: string;
  label: ReactNode;
  value: number;
  text: string;
  /** Context, not the point of the chart. It is drawn in gray. */
  isContext?: boolean;
}

/** Ranked horizontal bars on one baseline. Every value is printed, so the bars need no axis and no tooltip. */
export function Bars({ title, bars, max }: { title: string; bars: Bar[]; max?: number }) {
  const top = max ?? Math.max(...bars.map((bar) => bar.value), 0);
  return (
    <figure className="bars">
      <figcaption>{title}</figcaption>
      <ul>
        {bars.map((bar) => (
          <li key={bar.key}>
            <span className="bar-label">{bar.label}</span>
            <span className="bar-track">
              <span
                className={bar.isContext ? "bar context" : "bar"}
                style={{ inlineSize: `${top > 0 ? (100 * bar.value) / top : 0}%` }}
              />
              <span className="bar-value">{bar.text}</span>
            </span>
          </li>
        ))}
      </ul>
    </figure>
  );
}

export interface Column {
  key: string;
  label: string;
  value: number;
  text: string;
  isContext?: boolean;
}

/** Columns for a duty that falls over the years. Every column can be focused, and the table below has the same numbers. */
export function Columns({ title, columns }: { title: string; columns: Column[] }) {
  const top = Math.max(...columns.map((column) => column.value), 0.1);
  const firstFree = columns.findIndex((column) => column.value === 0);
  const end = firstFree < 0 ? columns.length - 1 : firstFree;
  return (
    <figure className="columns">
      <figcaption>{title}</figcaption>
      <ol>
        {columns.map((column, index) => {
          // Numbers on the first column, the first cut, and where the duty ends. The others show theirs on hover.
          const isLabelled = index < 2 || index === end;
          return (
            // biome-ignore lint/a11y/noNoninteractiveTabindex: the keyboard must reach the values, like the mouse
            <li key={column.key} tabIndex={0} aria-label={`${column.label}: ${column.text}`}>
              <span className="column-space">
                <span className={isLabelled ? "column-value" : "column-value on-hover"}>{column.text}</span>
                <span
                  className={column.isContext ? "column context" : "column"}
                  style={{ blockSize: `${(100 * column.value) / top}%` }}
                />
              </span>
              <span className="column-label">{column.label}</span>
            </li>
          );
        })}
      </ol>
    </figure>
  );
}
