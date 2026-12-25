import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { Link } from "react-router";
import { Markdown } from "~/lib/markdown";
import { fileQueries } from "./api";
import type { FileAnswer, FileSource } from "./contract";
import { texts } from "./texts";
import { visibleDraft } from "./use-file-chat";
import type { Shown } from "./viewer";

type OnShow = (shown: Shown) => void;

/** Own files open in the app with the passage marked. Official texts open at their publisher. */
function SourceLink({
  source,
  className,
  onShow,
  children,
}: {
  source: FileSource;
  className?: string;
  onShow: OnShow;
  /** The visible words. Screen readers also say where the link leads. */
  children: string;
}) {
  const label = `${children}: ${texts.answer.place(source.file_name, source.page)}`;
  if (source.url) {
    return (
      <a
        className={className}
        href={source.url}
        target="_blank"
        rel="noreferrer"
        aria-label={label}
        title={label}
      >
        {children}
      </a>
    );
  }
  const { file_id: fileId, file_name: name, page, boxes } = source;
  return (
    <button
      type="button"
      className={className}
      aria-label={label}
      title={label}
      onClick={() => onShow({ fileId, name, page, boxes })}
    >
      {children}
    </button>
  );
}

function Cited({ text, sources, onShow }: { text: string; sources: FileSource[]; onShow: OnShow }) {
  return (
    <Markdown
      text={text}
      reference={(number) => {
        const source = sources.find((candidate) => candidate.number === number);
        if (!source) return null; // its document was deleted
        return (
          <SourceLink source={source} className="cite" onShow={onShow}>
            {String(number)}
          </SourceLink>
        );
      }}
    />
  );
}

export function RunningAnswer({
  draft,
  sources,
  onShow,
}: {
  draft: string;
  sources: FileSource[];
  onShow: OnShow;
}) {
  const text = visibleDraft(draft);
  return (
    <div className="answer">
      {text ? (
        <Cited text={text} sources={sources} onShow={onShow} />
      ) : (
        <p className="muted" role="status">
          {sources.length > 0 ? texts.chat.reading(sources.length) : texts.chat.searching}
        </p>
      )}
    </div>
  );
}

export function Answer({ answer, onShow }: { answer: FileAnswer; onShow: OnShow }) {
  const { text, outcome, sources, removed } = answer;
  // Also an answer that says "the texts do not answer this" can go on with something that they do say.
  const isCited = /\[\d+\]/.test(text);
  return (
    <article className="answer">
      <Cited text={text} sources={sources} onShow={onShow} />
      {outcome === "not_found" && (
        <p className="note">
          {texts.answer.lookUp}
          <Link to="/tools">{texts.nav.tools}</Link>.
        </p>
      )}
      {removed > 0 && <p className="note">{texts.answer.removed(removed)}</p>}
      {isCited && sources.length === 0 && <p className="note">{texts.answer.deleted}</p>}
      {sources.length > 0 && (
        // Without an answer the passages are all there is, so they are visible at once.
        <details className="sources" open={!isCited}>
          <summary>
            {isCited ? texts.answer.sources(sources.length) : texts.answer.nearest(sources.length)}
          </summary>
          <ol>
            {sources.map((source) => (
              <Source key={source.number} source={source} isShort={!isCited} onShow={onShow} />
            ))}
          </ol>
        </details>
      )}
    </article>
  );
}

/** Characters of a passage that show what it is about. */
const PREVIEW = 160;

function Source({ source, isShort, onShow }: { source: FileSource; isShort: boolean; onShow: OnShow }) {
  const id = useId();
  const { data } = useQuery(fileQueries.files());
  const canOpen = source.url !== "" || (data?.allowance.can_open ?? true);
  return (
    <li value={source.number} aria-labelledby={id}>
      <strong id={id}>{texts.answer.place(source.file_name, source.page)}</strong>
      {source.heading && <small className="heading">{source.heading}</small>}
      {isShort && source.text.length > PREVIEW ? (
        <details className="preview">
          <summary>{source.text.slice(0, PREVIEW).trimEnd()}…</summary>
          <blockquote>{source.text}</blockquote>
        </details>
      ) : (
        <blockquote>{source.text}</blockquote>
      )}
      {source.scanned && <p className="note">{texts.answer.scanned}</p>}
      {canOpen && (
        <SourceLink source={source} className="link" onShow={onShow}>
          {source.url ? texts.answer.official : texts.answer.openButton}
        </SourceLink>
      )}
    </li>
  );
}
