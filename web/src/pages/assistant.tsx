import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type KeyboardEvent, useEffect, useReducer, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, send } from "~/api/client";
import { queries } from "~/api/queries";
import { readEvents } from "~/api/stream";
import { ErrorNote, Loaded } from "~/components/common";
import { Icon } from "~/components/icons";
import { StatementSheet } from "~/components/statement";
import { nameOf, useLanguage } from "~/i18n";
import { type ChatMessage, chatReducer, EMPTY_CHAT } from "~/lib/chat";
import { Markdown } from "~/lib/markdown";
import { SignInForm } from "./sign-in";

export function AssistantPage() {
  const { t } = useLanguage();
  const account = useQuery(queries.account());
  return (
    <>
      <title>{`${t.nav.assistant} – NiryatPath`}</title>
      <Loaded query={account}>
        {(user) =>
          user ? (
            <Chat />
          ) : (
            <>
              <p className="lead">{t.assistant.signIn}</p>
              <SignInForm />
            </>
          )
        }
      </Loaded>
    </>
  );
}

function Chat() {
  const { t, language } = useLanguage();
  const client = useQueryClient();
  const [params] = useSearchParams();
  const code = params.get("code") ?? "";
  const product = useQuery(queries.product(code));
  const conversations = useQuery(queries.conversations());
  const [chat, dispatch] = useReducer(chatReducer, EMPTY_CHAT);
  const [question, setQuestion] = useState("");
  const running = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const isBusy = chat.step !== "";

  useEffect(() => () => running.current?.abort(), []);
  const { length } = chat.messages;
  useEffect(() => {
    if (length > 0 || isBusy) end.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [length, isBusy]);

  async function follow(url: string, body: unknown) {
    const controller = new AbortController();
    running.current = controller;
    try {
      const response = await send("post", url, body, controller.signal);
      if (response.body) for await (const event of readEvents(response.body)) dispatch(event);
      await client.invalidateQueries({ queryKey: ["conversations"] });
    } catch (error) {
      const detail = controller.signal.aborted ? "" : (error as Error).message;
      dispatch({ event: "error", data: { detail } });
    }
  }

  function ask(text: string) {
    const asked = text.trim();
    if (asked.length < 2 || isBusy) return;
    setQuestion("");
    dispatch({ event: "ask", question: asked, id: crypto.randomUUID() });
    void follow("/api/v1/assistant/ask", {
      question: asked,
      conversation_id: chat.conversationId || null,
      product_code: code,
    });
  }

  function decide(approved: boolean) {
    dispatch({ event: "decide" });
    void follow(`/api/v1/assistant/conversations/${chat.conversationId}/decision`, { approved });
  }

  async function open(id: string) {
    const messages = await api.get("/api/v1/assistant/conversations/{conversation_id}", {
      path: { conversation_id: id },
    });
    dispatch({
      event: "open",
      conversationId: id,
      messages: messages.map(({ role, id: messageId, text, details, rating }) =>
        role === "user" ? { role, id: messageId, text } : { role, id: messageId, text, details, rating },
      ),
    });
  }

  async function remove() {
    await api.delete("/api/v1/assistant/conversations/{conversation_id}", {
      path: { conversation_id: chat.conversationId },
    });
    dispatch({ event: "open", conversationId: "", messages: [] });
    await client.invalidateQueries({ queryKey: ["conversations"] });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    ask(question);
  }

  function onKeyDown(event: KeyboardEvent) {
    // While a Hindi word is being composed, Enter belongs to the keyboard and not to us.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      ask(question);
    }
  }

  return (
    <div className="chat">
      <aside>
        <button type="button" onClick={() => dispatch({ event: "open", conversationId: "", messages: [] })}>
          <Icon name="plus" /> {t.assistant.newChat}
        </button>
        {conversations.data && conversations.data.length > 0 && (
          <details>
            <summary>{t.assistant.history}</summary>
            <ul>
              {conversations.data.map((item) => (
                <li key={item.id}>
                  <button type="button" className="quiet" onClick={() => void open(item.id)}>
                    {item.title}
                  </button>
                </li>
              ))}
            </ul>
          </details>
        )}
        {chat.conversationId && !isBusy && (
          <button type="button" className="quiet" onClick={() => void remove()}>
            {t.assistant.deleteChat}
          </button>
        )}
      </aside>
      <div className="chat-main">
        {chat.messages.length === 0 && (
          <div className="chat-start">
            <h1>{t.assistant.title}</h1>
            <p className="lead">{t.assistant.lead}</p>
            <ul className="examples">
              {t.assistant.examples.map((example) => (
                <li key={example}>
                  <button type="button" onClick={() => ask(example)}>
                    {example}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        <div role="log" className="messages">
          {chat.messages.map((message) => (
            <Message
              key={message.id}
              message={message}
              onRate={(rating) => {
                dispatch({ event: "rate", id: message.id, rating });
                void api.put("/api/v1/assistant/messages/{message_id}/feedback", {
                  path: { message_id: message.id },
                  body: { rating },
                });
              }}
            />
          ))}
        </div>
        {chat.removed.length > 0 && <p className="note">{t.assistant.removed}</p>}
        {isBusy && (
          <div className="message assistant" aria-busy="true">
            <p className="muted" role="status">
              {t.assistant.steps[chat.step] ?? t.loading}…
            </p>
            {chat.draft && <Markdown text={chat.draft} />}
          </div>
        )}
        {chat.approval && (
          <section className="panel approval">
            <h2>{t.assistant.approvalTitle}</h2>
            <p>{t.assistant.approvalText}</p>
            <StatementSheet content={chat.approval} />
            <div className="buttons">
              <button type="button" className="primary" onClick={() => decide(true)}>
                {t.assistant.approve}
              </button>
              <button type="button" onClick={() => decide(false)}>
                {t.assistant.reject}
              </button>
            </div>
          </section>
        )}
        {chat.error && <ErrorNote error={new Error(chat.error)} />}
        <div ref={end} />
        <form className="composer" onSubmit={submit} hidden={chat.approval !== null}>
          {product.data && <p className="muted">{t.assistant.about(nameOf(product.data, language))}</p>}
          <textarea
            aria-label={t.assistant.placeholder}
            placeholder={t.assistant.placeholder}
            rows={2}
            maxLength={2000}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={onKeyDown}
          />
          {isBusy ? (
            <button type="button" onClick={() => running.current?.abort()}>
              {t.assistant.stop}
            </button>
          ) : (
            <button type="submit" className="primary" disabled={question.trim().length < 2}>
              {t.assistant.send}
            </button>
          )}
        </form>
      </div>
    </div>
  );
}

function Message({ message, onRate }: { message: ChatMessage; onRate: (rating: 1 | -1) => void }) {
  const { t, language } = useLanguage();
  if (message.role === "user") return <div className="message user">{message.text}</div>;
  const { details } = message;
  const sources = details?.sources ?? [];
  const results = details?.results ?? [];
  const anchor = (number: number) => `source-${message.id}-${number}`;
  return (
    <article className="message assistant">
      <Markdown
        text={message.text}
        reference={(number) =>
          sources.some((source) => source.number === number) ? (
            <a
              className="cite"
              href={`#${anchor(number)}`}
              title={sources.find((s) => s.number === number)?.heading}
            >
              {number}
            </a>
          ) : (
            `[${number}]`
          )
        }
      />
      {details?.outcome === "fallback" && <p className="note">{t.assistant.simple}</p>}
      {results.some((result) => result.link) && (
        <p className="chips">
          {results
            .filter((result) => result.link)
            .map((result) => (
              <Link key={result.tool} to={result.link ?? "/"} className="chip">
                {t.assistant.open}: {language === "hi" ? result.title_hi : result.title}
              </Link>
            ))}
        </p>
      )}
      {sources.length > 0 && (
        <details className="sources">
          <summary>
            {t.assistant.sources} ({sources.length})
          </summary>
          <ol>
            {sources.map((source) => (
              <li key={source.passage_id} id={anchor(source.number)} value={source.number}>
                <strong>{source.heading}</strong> {source.text}{" "}
                {source.url && (
                  <a href={source.url} target="_blank" rel="noreferrer">
                    {source.publisher}
                  </a>
                )}
              </li>
            ))}
          </ol>
        </details>
      )}
      <div className="rating">
        <span className="muted">{t.assistant.helpful}</span>
        {([1, -1] as const).map((rating) => (
          <button
            key={rating}
            type="button"
            className="quiet"
            aria-label={rating === 1 ? t.yes : t.no}
            aria-pressed={message.rating === rating}
            onClick={() => onRate(rating)}
          >
            <Icon name={rating === 1 ? "up" : "down"} />
          </button>
        ))}
      </div>
    </article>
  );
}
