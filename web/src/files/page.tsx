/** The start page of the live version: the documents of the person, and questions to them. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  type DragEvent,
  type FormEvent,
  type KeyboardEvent,
  useEffect,
  useEffectEvent,
  useId,
  useRef,
  useState,
} from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";
import { ErrorNote, Loaded } from "~/components/common";
import { Icon } from "~/components/icons";
import { Answer, RunningAnswer } from "./answer";
import { fileQueries, files } from "./api";
import { type FileList as Files, LIMITS } from "./contract";
import { ChatNotice } from "./privacy";
import { Shelf } from "./shelf";
import { texts } from "./texts";
import { addFiles } from "./uploads";
import { useFileChat } from "./use-file-chat";
import { type Shown, Viewer } from "./viewer";
import "~/assistant.css";
import "./files.css";

/** Marks a change of the address that only gives the running conversation its name. */
const SAME_CHAT = { isSameChat: true };
const OFFICIAL_KEY = "niryat-official";

export function FilesPage() {
  const list = useQuery(fileQueries.files());
  return <Loaded query={list}>{(data) => <Desk data={data} />}</Loaded>;
}

function Desk({ data }: { data: Files }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const { data: choice } = useQuery(fileQueries.choice());
  const [params] = useSearchParams();
  const wanted = params.get("chat") ?? "";
  const [skipped, setSkipped] = useState<ReadonlySet<string>>(new Set());
  const [official, setOfficial] = useState(() => localStorage.getItem(OFFICIAL_KEY) !== "no");
  const [shown, setShown] = useState<Shown | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [words, setWords] = useState("");
  const newest = useRef<HTMLDivElement>(null);
  const { chat, ask, open, retry, stop } = useFileChat((id) => {
    if (id !== wanted)
      navigate(`/?chat=${id}`, { replace: true, preventScrollReset: true, state: SAME_CHAT });
  });

  const ready = data.files.filter((file) => file.status === "ready");
  const used = ready.filter((file) => !skipped.has(file.id));
  const canAsk = official || used.length > 0;
  // An empty list means "all of my files", so none at all has to be said in another way.
  const scope = {
    file_ids: used.length === ready.length ? [] : used.length > 0 ? used.map(({ id }) => id) : [NO_FILE],
    official,
  };
  const isBusy = chat.running !== null;
  const isEmpty = chat.turns.length === 0 && !chat.isLoading && !chat.problem;

  const arrive = useEffectEvent(() => {
    if (wanted === chat.conversationId && (wanted || location.state?.isSameChat)) return;
    void open(wanted);
  });
  // biome-ignore lint/correctness/useExhaustiveDependencies: every navigation has its own key, also to the same address
  useEffect(() => arrive(), [location.key]);

  // A new question moves to the top, and its answer grows below it. Nothing moves while people read.
  const newestKey = chat.turns.at(-1)?.key;
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs for a new question
  useEffect(() => {
    const isCalm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    newest.current?.scrollIntoView({ block: "start", behavior: isCalm ? "auto" : "smooth" });
  }, [newestKey]);

  const refresh = () => void client.invalidateQueries({ queryKey: fileQueries.files().queryKey });
  const known = () => client.getQueryData(fileQueries.files().queryKey)?.files ?? [];
  const add = (chosen: Iterable<File>) => addFiles(chosen, known, refresh);

  function submit(question: string) {
    if (question.trim().length < 2 || isBusy || !canAsk) return;
    setWords("");
    ask(question.trim(), scope);
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setIsDragging(false);
    if (event.dataTransfer.files.length > 0) add(event.dataTransfer.files);
  }

  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: a larger target for the mouse, the button does the same
    <div
      className="desk"
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        setIsDragging(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIsDragging(false);
      }}
      onDrop={onDrop}
    >
      <title>{isEmpty ? "NiryatPath" : `${texts.chat.page} – NiryatPath`}</title>
      <div className={isEmpty ? "assistant empty" : "assistant"}>
        <Conversations id={chat.conversationId} isEmpty={isEmpty} isBusy={isBusy} />
        {isEmpty && <ChatNotice />}
        {isEmpty ? (
          <header className="welcome">
            <h1>{texts.title}</h1>
            <p className="lead">{texts.lead}</p>
          </header>
        ) : (
          <h1 className="visually-hidden">{texts.chat.page}</h1>
        )}
        {chat.isLoading && (
          <p className="muted" role="status">
            {texts.loading}
          </p>
        )}
        <div role="log" className="turns" hidden={isEmpty}>
          {chat.turns.map(({ key, question, answer }, index) => {
            const isNewest = index === chat.turns.length - 1;
            return (
              <div
                key={key}
                className={isNewest && !chat.problem ? "turn tall" : "turn"}
                ref={isNewest ? newest : undefined}
              >
                <div className="own">
                  <p className="own-words">{question}</p>
                </div>
                {answer && (
                  <Answer
                    answer={answer}
                    onShow={setShown}
                    onReply={isNewest && !isBusy && canAsk ? submit : undefined}
                  />
                )}
                {isNewest && chat.running && <RunningAnswer {...chat.running} onShow={setShown} />}
              </div>
            );
          })}
        </div>
        {chat.problem && (
          <ErrorNote
            error={new Error(chat.problem)}
            {...(chat.turns.length > 0 && { onRetry: () => retry(scope) })}
          />
        )}
        <div className="composer-dock">
          {!canAsk && <p className="note">{texts.chat.nothingToSearch}</p>}
          <QuestionBox
            words={words}
            onWords={setWords}
            onSend={() => submit(words)}
            onStop={stop}
            isBusy={isBusy}
            isDisabled={!canAsk}
            placeholder={isEmpty ? texts.chat.placeholder : texts.chat.placeholderNext}
          />
        </div>
        {isEmpty && canAsk && (
          <ul className="examples" aria-label={texts.chat.examples}>
            {texts.chat.exampleQuestions.map((example) => (
              <li key={example}>
                <button type="button" onClick={() => submit(example)}>
                  {example}
                </button>
              </li>
            ))}
          </ul>
        )}
        <p className="disclaimer">
          {data.allowance.questions_left <= 5 && <>{texts.chat.left(data.allowance.questions_left)} </>}
          {texts.chat.disclaimer} {choice?.may_read && <>{texts.privacy.reminder} </>}
          <Link to="/privacy">{texts.privacy.link}</Link>
        </p>
      </div>
      <Shelf
        data={data}
        skipped={skipped}
        onSkip={(id, isSkipped) => {
          const next = new Set(skipped);
          if (isSkipped) next.add(id);
          else next.delete(id);
          setSkipped(next);
        }}
        official={official}
        onOfficial={(isOn) => {
          setOfficial(isOn);
          localStorage.setItem(OFFICIAL_KEY, isOn ? "yes" : "no");
        }}
        onFiles={add}
        onShow={setShown}
      />
      {isDragging && (
        <p className="drop" aria-hidden="true">
          {texts.shelf.drop}
        </p>
      )}
      {shown && <Viewer key={`${shown.fileId} ${shown.page}`} shown={shown} onClose={() => setShown(null)} />}
    </div>
  );
}

/** No file has this id. */
const NO_FILE = "00000000-0000-0000-0000-000000000000";

function QuestionBox({
  words,
  onWords,
  onSend,
  onStop,
  isBusy,
  isDisabled,
  placeholder,
}: {
  words: string;
  onWords: (words: string) => void;
  onSend: () => void;
  onStop: () => void;
  isBusy: boolean;
  isDisabled: boolean;
  placeholder: string;
}) {
  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      onSend();
    }
  }
  function onSubmit(event: FormEvent) {
    event.preventDefault();
    onSend();
  }
  return (
    <form className="composer" onSubmit={onSubmit}>
      <textarea
        aria-label={texts.chat.label}
        placeholder={placeholder}
        rows={1}
        maxLength={LIMITS.question}
        value={words}
        onChange={(event) => onWords(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <div className="composer-tools">
        {isBusy ? (
          <button type="button" className="primary" title={texts.chat.stop} onClick={onStop}>
            <Icon name="stop" />
            <span className="visually-hidden">{texts.chat.stop}</span>
          </button>
        ) : (
          <button
            type="submit"
            className="primary"
            title={texts.chat.send}
            disabled={isDisabled || words.trim().length < 2}
          >
            <Icon name="send" />
            <span className="visually-hidden">{texts.chat.send}</span>
          </button>
        )}
      </div>
    </form>
  );
}

function Conversations({ id, isEmpty, isBusy }: { id: string; isEmpty: boolean; isBusy: boolean }) {
  const menu = useId();
  const client = useQueryClient();
  const navigate = useNavigate();
  const { data = [] } = useQuery(fileQueries.conversations());
  const remove = useMutation({
    mutationFn: () => files.removeConversation(id),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: fileQueries.conversations().queryKey });
      await navigate("/");
    },
  });
  return (
    <div className="chat-tools">
      {!isEmpty && (
        <button type="button" className="quiet" onClick={() => navigate("/")}>
          <Icon name="plus" /> {texts.chat.new}
        </button>
      )}
      {data.length > 0 && (
        <button type="button" className="quiet" popoverTarget={menu}>
          <Icon name="clock" /> {texts.chat.history}
        </button>
      )}
      <div id={menu} popover="auto" className="history">
        <ul>
          {data.map((item) => (
            <li key={item.id}>
              <Link
                to={`/?chat=${item.id}`}
                aria-current={item.id === id ? "page" : undefined}
                onClick={(event) => event.currentTarget.closest<HTMLElement>("[popover]")?.hidePopover()}
              >
                {item.title}
              </Link>
            </li>
          ))}
        </ul>
        {id && !isBusy && (
          <button
            type="button"
            className="quiet"
            popoverTarget={menu}
            popoverTargetAction="hide"
            onClick={() => remove.mutate()}
          >
            {texts.chat.delete}
          </button>
        )}
      </div>
    </div>
  );
}
