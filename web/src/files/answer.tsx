import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { Link } from "react-router";
import { Markdown } from "~/lib/markdown";
import { fileQueries } from "./api";
import { divide, type FileAnswer, type FileSource, withReplies } from "./contract";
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

/** Next steps, a question back, and replies to tap. It has no source, so it stands apart and says so. */
function Advice({
  text,
  sources,
  onShow,
  onReply,
}: {
  text: string;
  sources: FileSource[];
  onShow: OnShow;
  /** Only the newest answer has one, because a reply goes on from there. */
  onReply?: ((reply: string) => void) | undefined;
}) {
  const title = useId();
  const [steps, replies] = withReplies(text);
  if (!steps) return null;
  return (
    <section className="advice" aria-labelledby={title}>
      <h2 id={title}>{texts.answer.advice}</h2>
      <Cited text={steps} sources={sources} onShow={onShow} />
      {onReply && replies.length > 0 && (
        <ul className="replies" aria-label={texts.answer.replies}>
          {[...new Set(replies)].map((reply) => (
            <li key={reply}>
              <button type="button" onClick={() => onReply(reply)}>
                {reply}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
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
  const [facts, advice] = visibleDraft(draft);
  return (
    <div className="answer">
      {facts && <Cited text={facts} sources={sources} onShow={onShow} />}
      {advice && <Advice text={advice} sources={sources} onShow={onShow} />}
      {!facts && !advice && (
        <p className="muted" role="status">
          {sources.length > 0 ? texts.chat.reading(sources.length) : texts.chat.searching}
        </p>
      )}
    </div>
  );
}

export function Answer({
  answer,
  onShow,
  onReply,
}: {
  answer: FileAnswer;
  onShow: OnShow;
  onReply?: ((reply: string) => void) | undefined;
}) {
  const { text, outcome, sources, removed } = answer;
  const [facts, advice] = divide(text);
  // Also an answer that says "the texts do not answer this" can go on with something that they do say.
  const isCited = /\[\d+\]/.test(text);
  const own = sources.filter(({ url }) => url === "").length;
  return (
    <article className="answer">
      {facts && <Cited text={facts} sources={sources} onShow={onShow} />}
      {advice && <Advice text={advice} sources={sources} onShow={onShow} onReply={onReply} />}
      {outcome === "not_found" && (
        <p className="note">
          {texts.answer.lookUp}
          <Link to="/tools">{texts.nav.tools}</Link>.
        </p>
      )}
      {removed > 0 && <p className="note">{texts.answer.removed(removed)}</p>}
      {isCited && sources.length === 0 && <p className="note">{texts.answer.deleted}</p>}
      {sources.length > 0 && (
        // Without an answer and without advice the passages are all there is, so they are visible at once.
        <details className="sources" open={!isCited && !advice}>
          <summary>
            {isCited ? texts.answer.sources(sources.length) : texts.answer.nearest(sources.length)}
            {own > 0 && <small> · {texts.answer.ownOf(own, sources.length)}</small>}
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

function openWords({ url, file_name: name }: FileSource): string {
  if (!url) return texts.answer.openButton;
  return texts.answer.isGuide(name) ? texts.answer.guide : texts.answer.official;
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
      {source.url === "" && <small className="heading">{texts.answer.own}</small>}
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
          {openWords(source)}
        </SourceLink>
      )}
    </li>
  );
}
