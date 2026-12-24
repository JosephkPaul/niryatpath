import { useQuery } from "@tanstack/react-query";
import {
  type ClipboardEvent,
  type DragEvent,
  useEffect,
  useEffectEvent,
  useMemo,
  useRef,
  useState,
} from "react";
import { Link, useLocation, useNavigate, useNavigationType, useSearchParams } from "react-router";
import type { Schema } from "~/api/client";
import { queries } from "~/api/queries";
import { CaseChips } from "~/components/assistant/case-chips";
import { Composer } from "~/components/assistant/composer";
import { History } from "~/components/assistant/history";
import { Answer, LiveAnswer, OwnMessage, QuestionPointer } from "~/components/assistant/message";
import { ReadingCard } from "~/components/assistant/reading-card";
import { useChat } from "~/components/assistant/use-chat";
import { useDocument } from "~/components/assistant/use-document";
import { ErrorNote } from "~/components/common";
import { StatementSheet } from "~/components/statement";
import { nameOf, say, useLanguage } from "~/i18n";
import { EXAMPLES, languageOf, useAssistantTexts } from "~/i18n/assistant";
import { isBusy, type Problem, turnsOf } from "~/lib/chat";
import { ASSISTANT } from "~/lib/paths";
import "../assistant.css";

/** Marks a change of the address that only gives the running conversation its name. */
const SAME_CHAT = { isSameChat: true };

export function AssistantPage() {
  const { t, language, setLanguage } = useLanguage();
  const texts = useAssistantTexts();
  const navigate = useNavigate();
  const navigation = useNavigationType();
  const location = useLocation();
  const [params] = useSearchParams();
  const code = params.get("code") ?? "";
  const wanted = params.get("chat") ?? "";

  const { chat, ask, open, decide, retry, stop, rate } = useChat((id) => {
    if (id !== wanted) {
      navigate(`${ASSISTANT}?chat=${id}`, { replace: true, preventScrollReset: true, state: SAME_CHAT });
    }
  });
  const { data: abilities } = useQuery(queries.abilities());
  const product = useQuery(queries.product(code));
  const paper = useDocument(abilities);
  const [words, setWords] = useState("");
  const [isDragging, setIsDragging] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const newest = useRef<HTMLDivElement>(null);

  const busy = isBusy(chat);
  const turns = useMemo(() => turnsOf(chat.messages), [chat.messages]);
  const lastMessage = chat.messages.at(-1);
  const newestId = turns.at(-1)?.[0]?.id;
  const isEmpty = !newestId && !chat.conversationId && !chat.problem && !paper.shown;
  const openQuestion = lastMessage?.role === "assistant" && lastMessage.details?.question;

  /** Words that the user typed or said. Their script decides about the language, a tap does not. */
  function sendWords(text: string, heard?: Schema["Heard"], isNew = false) {
    const question = text.trim();
    if (question.length < 2 || (busy && !isNew)) return;
    const spokenLanguage = heard && heard.language !== "en" ? heard.language : null;
    const found = languageOf(question) ?? spokenLanguage ?? language;
    if (found !== language) setLanguage(found);
    setWords("");
    ask({ question, language: found, spoken: Boolean(heard), product_code: code }, question, isNew);
  }

  function sendTap(label: Schema["Text"], tap: Pick<Schema["Question"], "facts" | "topic">) {
    if (!busy) ask({ question: say(label, language), language, product_code: code, ...tap });
  }

  function sendFacts(facts: Schema["CaseFacts"], title: string) {
    if (busy || !paper.shown) return;
    const question = words.trim();
    ask({ question, language, facts, document: paper.shown.name, product_code: code }, question || title);
    setWords("");
    paper.clear();
  }

  function write(text: string) {
    setWords(text);
    input.current?.focus();
  }

  const arrive = useEffectEvent(() => {
    const isSame = wanted === chat.conversationId;
    if (isSame && (wanted || location.state?.isSameChat)) return;
    paper.clear();
    void open(wanted);
    const asked = params.get("ask") ?? "";
    if (wanted || !asked) return;
    // Only a link inside the app may speak for the user. Another website or a reload only fills in the words.
    if (navigation === "PUSH" && location.state?.send) {
      navigate(ASSISTANT, { replace: true, state: SAME_CHAT });
      sendWords(asked, undefined, true);
    } else setWords(asked);
  });
  // biome-ignore lint/correctness/useExhaustiveDependencies: every navigation has its own key, also to the same address
  useEffect(() => arrive(), [location.key]);

  // A new question moves to the top, and its answer grows below it. Nothing moves while people read.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs for a new question and after a decision
  useEffect(() => {
    const turn = newest.current;
    if (!turn) return;
    const isCalm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!chat.approval) turn.scrollIntoView({ block: "start", behavior: isCalm ? "auto" : "smooth" });
    // The button that was tapped is gone now, so the keyboard goes on from here.
    if (document.activeElement === document.body) turn.focus({ preventScroll: true });
  }, [newestId, chat.approval]);

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setIsDragging(false);
    show(event.dataTransfer.files);
  }

  function onPaste(event: ClipboardEvent) {
    if (event.clipboardData.files.length === 0) return;
    event.preventDefault();
    show(event.clipboardData.files);
  }

  function show(files: FileList) {
    const [file] = files;
    if (file && canRead && !busy) void paper.read(file);
  }

  const canRead = abilities?.photos || abilities?.documents;
  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: a larger target for the mouse, the paperclip does the same
    <div
      className={isEmpty ? "assistant empty" : "assistant"}
      onDragOver={(event) => {
        if (!canRead || !event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        setIsDragging(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIsDragging(false);
      }}
      onDrop={onDrop}
      onPaste={onPaste}
    >
      <title>{isEmpty ? "NiryatPath" : `${texts.page} – NiryatPath`}</title>
      <History
        conversationId={chat.conversationId}
        isEmpty={isEmpty}
        isBusy={busy}
        onNew={() => navigate(ASSISTANT)}
      />
      {isEmpty ? (
        <header className="welcome">
          <h1>{texts.title}</h1>
          <p className="lead">{texts.lead}</p>
        </header>
      ) : (
        <h1 className="visually-hidden">{texts.page}</h1>
      )}
      <div role="log" className="turns" hidden={isEmpty}>
        {turns.map((turn, index) => {
          const isNewest = index === turns.length - 1;
          // Room below the question, so that it can move to the top before its answer is long enough.
          const isTall = isNewest && !chat.problem && !paper.shown;
          return (
            <div
              key={turn[0]?.id}
              className={isTall ? "turn tall" : "turn"}
              ref={isNewest ? newest : undefined}
              tabIndex={-1}
            >
              {turn.map((message) =>
                message.role === "user" ? (
                  <OwnMessage
                    key={message.id}
                    message={message}
                    {...(isNewest &&
                      message.spoken && {
                        onEdit: () => {
                          if (busy) stop();
                          write(message.text);
                        },
                      })}
                  />
                ) : (
                  <Answer
                    key={message.id}
                    message={message}
                    isLast={message === lastMessage && !busy}
                    onChoice={({ label, facts }) => sendTap(label, { facts: facts ?? null })}
                    onSuggestion={({ label, topic }) => sendTap(label, { topic: topic ?? null })}
                    onRate={(rating) => void rate(message, rating)}
                  />
                ),
              )}
              {isNewest && chat.hasRemoved && <p className="note">{texts.removed}</p>}
              {isNewest && chat.run && <LiveAnswer run={chat.run} isWaiting={!busy} />}
              {isNewest && chat.approval && (
                <Approval content={chat.approval} onDecide={(approved) => decide(approved, language)} />
              )}
            </div>
          );
        })}
      </div>
      {!isEmpty && !newestId && !chat.problem && !paper.shown && (
        <p className="muted" role="status">
          {t.loading}
        </p>
      )}
      {chat.problem && (
        <ProblemNote
          problem={chat.problem}
          // A document without words cannot be asked again after a reload.
          onRetry={lastMessage?.text === "" ? undefined : () => retry(language)}
        />
      )}
      {paper.shown && <ReadingCard document={paper.shown} onUse={sendFacts} onDiscard={paper.clear} />}
      <div className="composer-dock" hidden={chat.approval !== null}>
        {openQuestion && !busy && <QuestionPointer question={openQuestion} />}
        {paper.problem && (
          <p className="note" role="alert">
            {paper.problem}
          </p>
        )}
        {chat.case ? (
          <CaseChips
            facts={chat.case}
            onCorrect={(start) => write(words.trim() ? `${words.trim()} ${start}` : start)}
          />
        ) : (
          product.data && <p className="muted">{texts.about(nameOf(product.data, language))}</p>
        )}
        <Composer
          words={words}
          onWords={setWords}
          onSend={() => sendWords(words)}
          onStop={stop}
          onHeard={(heard) => sendWords(heard.text, heard)}
          onFile={(file) => void paper.read(file)}
          placeholder={
            isEmpty ? texts.placeholder : openQuestion ? texts.placeholderAnswer : texts.placeholderNext
          }
          isBusy={busy}
          abilities={abilities}
          input={input}
        />
      </div>
      {isEmpty && (
        <ul className="examples" aria-label={texts.examples}>
          {EXAMPLES[language].map((example) => (
            <li key={example}>
              <button type="button" onClick={() => sendWords(example)}>
                {example}
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="disclaimer">{texts.disclaimer}</p>
      {isDragging && (
        <p className="drop" aria-hidden="true">
          {texts.file.drop}
        </p>
      )}
    </div>
  );
}

function ProblemNote({ problem, onRetry }: { problem: Problem; onRetry: (() => void) | undefined }) {
  const { t } = useLanguage();
  const texts = useAssistantTexts();
  const { data: account } = useQuery(queries.account());
  if (problem.kind === "stopped") {
    return (
      <p className="stopped muted">
        {texts.stopped}{" "}
        {onRetry && (
          <button type="button" className="quiet" onClick={onRetry}>
            {t.tryAgain}
          </button>
        )}
      </p>
    );
  }
  const error = new Error(problem.detail);
  if (problem.kind === "failed") return <ErrorNote error={error} {...(onRetry && { onRetry })} />;
  return (
    <>
      <ErrorNote error={error} />
      {account?.is_guest && (
        <p className="buttons">
          <Link to="/sign-in">{t.keep}</Link>
        </p>
      )}
    </>
  );
}

/** A Statement on Origin is a legal declaration, so the user sees all of it before it is saved. */
function Approval({
  content,
  onDecide,
}: {
  content: Schema["StatementContent"];
  onDecide: (approved: boolean) => void;
}) {
  const texts = useAssistantTexts();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  return (
    <section className="panel approval">
      <h2 ref={heading} tabIndex={-1}>
        {texts.approvalTitle}
      </h2>
      <p>{texts.approvalText}</p>
      <StatementSheet content={content} />
      <div className="buttons">
        <button type="button" className="primary" onClick={() => onDecide(true)}>
          {texts.approve}
        </button>
        <button type="button" onClick={() => onDecide(false)}>
          {texts.reject}
        </button>
      </div>
    </section>
  );
}
