import { type MouseEvent, useEffect, useId, useState } from "react";
import { Link } from "react-router";
import type { Schema } from "~/api/client";
import { Icon } from "~/components/icons";
import { say, useLanguage } from "~/i18n";
import { useAssistantTexts } from "~/i18n/assistant";
import type { AssistantMessage, Run, UserMessage } from "~/lib/chat";
import { Markdown } from "~/lib/markdown";
import { ResultCards } from "./cards";

export function OwnMessage({ message, onEdit }: { message: UserMessage; onEdit?: () => void }) {
  const texts = useAssistantTexts();
  return (
    <div className="own">
      <p className="own-words">
        <span className="visually-hidden">{texts.you}: </span>
        {message.document && (
          <span className="mark">
            <Icon name="clip" />
            <span className="visually-hidden">{texts.document}: </span>
            {message.document}
          </span>
        )}
        {message.spoken && (
          <span className="mark" title={texts.spoken}>
            <Icon name="mic" />
            <span className="visually-hidden">{texts.spoken}: </span>
          </span>
        )}
        {message.text}
      </p>
      {onEdit && (
        <button type="button" className="quiet" onClick={onEdit}>
          {texts.editWords}
        </button>
      )}
    </div>
  );
}

const SIGN = { done: "done", failed: "close", active: "clock" } as const;

function StepList({ steps }: { steps: Schema["Step"][] }) {
  const { language } = useLanguage();
  return (
    <ul className="steps">
      {steps.map((step) => (
        <li key={step.id} className={step.state}>
          <Icon name={SIGN[step.state]} />
          {say(step.text, language)}
        </li>
      ))}
    </ul>
  );
}

function FoldedSteps({ steps }: { steps: Schema["Step"][] }) {
  const texts = useAssistantTexts();
  if (steps.length === 0) return null;
  return (
    <details className="folded">
      <summary>{texts.worked}</summary>
      <StepList steps={steps} />
    </details>
  );
}

/** The answer while it is made. `isWaiting` means that the user decides now, so the work is folded. */
export function LiveAnswer({ run, isWaiting }: { run: Run; isWaiting: boolean }) {
  const { language } = useLanguage();
  const texts = useAssistantTexts();
  const current = run.steps.findLast((step) => step.state === "active") ?? run.steps.at(-1);
  return (
    <div className="answer" aria-busy={!isWaiting}>
      {isWaiting ? (
        <FoldedSteps steps={run.steps} />
      ) : (
        <>
          {/* Only the newest step is read out. The words of the draft would interrupt each other. */}
          <p role="status" className={run.steps.length > 0 ? "visually-hidden" : "thinking"}>
            {current ? say(current.text, language) : `${texts.working}…`}
          </p>
          <StepList steps={run.steps} />
        </>
      )}
      <ResultCards results={run.results} />
      {run.draft && <Markdown text={run.draft} />}
    </div>
  );
}

interface AnswerProps {
  message: AssistantMessage;
  /** Only the newest answer can be continued with a tap. */
  isLast: boolean;
  onChoice: (choice: Schema["Choice"]) => void;
  onSuggestion: (suggestion: Schema["Suggestion"]) => void;
  onRate: (rating: 1 | -1) => void;
}

export function Answer({ message, isLast, onChoice, onSuggestion, onRate }: AnswerProps) {
  const texts = useAssistantTexts();
  const id = useId();
  const { details } = message;
  const sources = details?.sources ?? [];

  /** The sources are folded, and a link alone would lead to an invisible place. */
  function showSource(event: MouseEvent) {
    event.preventDefault();
    const target = document.getElementById(event.currentTarget.getAttribute("href")?.slice(1) ?? "");
    target?.closest("details")?.setAttribute("open", "");
    target?.focus();
  }

  return (
    <article className="answer">
      <FoldedSteps steps={details?.steps ?? []} />
      <ResultCards results={details?.results ?? []} />
      <Markdown
        text={message.text}
        reference={(number) => {
          const source = sources.find((candidate) => candidate.number === number);
          if (!source) return `[${number}]`;
          return (
            <a className="cite" href={`#${id}-${number}`} title={source.heading} onClick={showSource}>
              {number}
            </a>
          );
        }}
      />
      {details?.outcome === "fallback" && <p className="note">{texts.simple}</p>}
      {details?.statement_id && (
        <p className="buttons">
          <Link to={`/my/documents/${details.statement_id}`}>{texts.openDocument}</Link>
        </p>
      )}
      {details?.question && <Question question={details.question} onChoice={isLast ? onChoice : undefined} />}
      {isLast && <Suggestions items={details?.suggestions ?? []} onChoose={onSuggestion} />}
      <footer className="answer-foot">
        <Sources sources={sources} id={id} />
        <Rating rating={message.rating} onRate={onRate} />
      </footer>
    </article>
  );
}

const OPEN_QUESTION = "open-question";

/** On a phone the cards can push the question out of sight. This line above the input leads to it. */
export function QuestionPointer({ question }: { question: Schema["NextQuestion"] }) {
  const { language } = useLanguage();
  const [isSeen, setIsSeen] = useState(true);
  // biome-ignore lint/correctness/useExhaustiveDependencies: every question has its own element
  useEffect(() => {
    const target = document.getElementById(OPEN_QUESTION);
    if (!target) return;
    const watch = new IntersectionObserver(([entry]) => setIsSeen(entry?.isIntersecting ?? true), {
      rootMargin: "0px 0px -140px 0px", // the input covers this part
    });
    watch.observe(target);
    return () => watch.disconnect();
  }, [question]);
  if (isSeen) return null;
  return (
    <button
      type="button"
      className="pointer"
      onClick={() => document.getElementById(OPEN_QUESTION)?.scrollIntoView({ block: "center" })}
    >
      <span aria-hidden="true">↓</span> {say(question.text, language)}
    </button>
  );
}

function Question({
  question,
  onChoice,
}: {
  question: Schema["NextQuestion"];
  onChoice: ((choice: Schema["Choice"]) => void) | undefined;
}) {
  const { language } = useLanguage();
  const id = useId();
  const why = question.why && say(question.why, language);
  const choices = question.choices ?? [];
  return (
    <section className="question" id={onChoice && OPEN_QUESTION} aria-labelledby={id}>
      <h2 id={id}>{say(question.text, language)}</h2>
      {why && onChoice && <p className="muted">{why}</p>}
      {onChoice && choices.length > 0 && (
        <div className="choices">
          {choices.map((choice) => (
            <button key={choice.label.en} type="button" onClick={() => onChoice(choice)}>
              {say(choice.label, language)}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function Suggestions({
  items,
  onChoose,
}: {
  items: Schema["Suggestion"][];
  onChoose: (suggestion: Schema["Suggestion"]) => void;
}) {
  const { language } = useLanguage();
  const texts = useAssistantTexts();
  if (items.length === 0) return null;
  return (
    <ul className="suggestions" aria-label={texts.suggestions}>
      {items.slice(0, 3).map((item) => (
        <li key={item.label.en}>
          {item.link ? (
            <Link to={item.link}>{say(item.label, language)}</Link>
          ) : (
            <button type="button" onClick={() => onChoose(item)}>
              {say(item.label, language)}
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

function Sources({ sources, id }: { sources: Schema["Source"][]; id: string }) {
  const texts = useAssistantTexts();
  if (sources.length === 0) return null;
  return (
    <details className="sources">
      <summary>
        {texts.sources} ({sources.length})
      </summary>
      <ol>
        {sources.map((source) => (
          <li key={source.passage_id} id={`${id}-${source.number}`} value={source.number} tabIndex={-1}>
            <strong>{source.heading}</strong> {source.place && <small>{source.place}</small>}
            <p>{source.text}</p>
            {source.version && (
              <p>
                <small>{source.version}</small>
              </p>
            )}
            {source.url && (
              <a href={source.url} target="_blank" rel="noreferrer">
                {source.publisher}
              </a>
            )}{" "}
            {source.file_url && (
              <a href={source.file_url} target="_blank" rel="noreferrer">
                {texts.sourceCopy}
              </a>
            )}
          </li>
        ))}
      </ol>
      <Link to="/documents">{texts.allDocuments}</Link>
    </details>
  );
}

function Rating({ rating: current, onRate }: { rating: number | null; onRate: (rating: 1 | -1) => void }) {
  const { t } = useLanguage();
  const texts = useAssistantTexts();
  return (
    <fieldset className="rating">
      <legend className="visually-hidden">{texts.helpful}</legend>
      {([1, -1] as const).map((rating) => (
        <button
          key={rating}
          type="button"
          className="quiet"
          aria-label={rating === 1 ? t.yes : t.no}
          title={texts.helpful}
          aria-pressed={current === rating}
          onClick={() => onRate(rating)}
        >
          <Icon name={rating === 1 ? "up" : "down"} />
        </button>
      ))}
    </fieldset>
  );
}
