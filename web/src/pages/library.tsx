import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { Schema } from "~/api/client";
import { queries } from "~/api/queries";
import { Field, Loaded } from "~/components/common";
import { useLanguage } from "~/i18n";
import { day } from "~/lib/format";

type Item = Schema["LibraryDocument"];

const KINDS = ["agreement", "eu-law", "guidance", "india", "table"] as const satisfies Item["kind"][];

/** Every word has to appear somewhere, so "toys 2025" and "2025 toys" find the same law. */
function matches(item: Item, words: string): boolean {
  const text = `${item.name} ${item.title} ${item.publisher}`.toLowerCase();
  return words
    .toLowerCase()
    .split(/\s+/)
    .every((word) => text.includes(word));
}

/** The official texts behind the answers. The texts and their names exist only in English. */
export function LibraryPage() {
  const { t } = useLanguage();
  const [words, setWords] = useState("");
  const library = useQuery(queries.library());
  return (
    <>
      <title>{`${t.library.title} – NiryatPath`}</title>
      <h1>{t.library.title}</h1>
      <p className="lead">{t.library.lead}</p>
      <Loaded query={library}>
        {(items) => {
          const found = items.filter((item) => matches(item, words));
          return (
            <>
              <Field
                type="search"
                label={t.library.find}
                value={words}
                onChange={(event) => setWords(event.target.value)}
              />
              <p role="status" className="muted">
                {t.library.count(found.length, items.length)}
              </p>
              {KINDS.map((kind) => (
                <Group key={kind} kind={kind} items={found.filter((item) => item.kind === kind)} />
              ))}
            </>
          );
        }}
      </Loaded>
    </>
  );
}

function Group({ kind, items }: { kind: Item["kind"]; items: Item[] }) {
  const { t } = useLanguage();
  if (items.length === 0) return null;
  return (
    <section>
      <h2>{t.library.kinds[kind]}</h2>
      <ul className="list library">
        {items.map((item) => (
          <DocumentItem key={item.id} item={item} />
        ))}
      </ul>
    </section>
  );
}

function DocumentItem({ item }: { item: Item }) {
  const { t, language } = useLanguage();
  return (
    <li>
      <div>
        <h3 lang="en">{item.name}</h3>
        <details>
          <summary>
            {t.library.about}
            <span className="visually-hidden" lang="en">
              : {item.name}
            </span>
          </summary>
          <p lang="en">{item.title}</p>
          <p>{t.library.version(day(item.version, language))}</p>
          {item.note && <p lang="en">{item.note}</p>}
          <p>{item.is_searched ? t.library.cited : t.library.notCited}</p>
          <p lang="en">
            {item.publisher}. {item.licence}.
          </p>
        </details>
      </div>
      <p className="buttons">
        {item.is_available && (
          <a href={`/api/v1/library/${item.id}`} target="_blank" rel="noreferrer">
            {item.is_pdf ? t.library.openPdf : t.library.openPage}
            <span className="visually-hidden" lang="en">
              : {item.name}
            </span>
          </a>
        )}
        <a href={item.url} target="_blank" rel="noreferrer">
          {t.library.official}
          <span className="visually-hidden" lang="en">
            : {item.name}
          </span>
        </a>
      </p>
    </li>
  );
}
