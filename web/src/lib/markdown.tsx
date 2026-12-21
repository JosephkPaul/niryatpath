/**
 * Shows the little Markdown that the assistant uses: paragraphs, bold text, lists and [1] references.
 * It builds React elements and never HTML strings, so an answer cannot inject anything into the page.
 */

import { Fragment, type ReactNode } from "react";

function inline(text: string, reference: (number: number) => ReactNode): ReactNode[] {
  let position = 0;
  return text
    .split(/(\*\*[^*]+\*\*|\[\d+\])/)
    .filter(Boolean)
    .map((part) => {
      const key = position;
      position += part.length;
      if (part.startsWith("**")) return <strong key={key}>{part.slice(2, -2)}</strong>;
      const number = /^\[(\d+)\]$/.exec(part)?.[1];
      return <Fragment key={key}>{number ? reference(Number(number)) : part}</Fragment>;
    });
}

export function Markdown({
  text,
  reference = (number) => `[${number}]`,
}: {
  text: string;
  reference?: (number: number) => ReactNode;
}) {
  const blocks: { key: number; items: string[]; isList: boolean }[] = [];
  text.split("\n").forEach((line, key) => {
    const item = /^\s*(?:[-*•]|\d+[.)])\s+(.*)$/.exec(line)?.[1];
    const last = blocks.at(-1);
    if (line.trim() === "") blocks.push({ key, items: [], isList: false });
    else if (item !== undefined && last?.isList) last.items.push(item);
    else if (item !== undefined) blocks.push({ key, items: [item], isList: true });
    else if (last && !last.isList && last.items.length > 0) last.items.push(line);
    else blocks.push({ key, items: [line], isList: false });
  });
  return blocks
    .filter((block) => block.items.length > 0)
    .map((block) =>
      block.isList ? (
        <ul key={block.key}>
          {block.items.map((item) => (
            <li key={item}>{inline(item, reference)}</li>
          ))}
        </ul>
      ) : (
        <p key={block.key}>
          {block.items.map((line, index) => (
            <Fragment key={line}>
              {index > 0 && <br />}
              {inline(line, reference)}
            </Fragment>
          ))}
        </p>
      ),
    );
}
