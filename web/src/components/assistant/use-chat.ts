import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { useEffect, useReducer, useRef } from "react";
import { ApiError, api, type Schema, send } from "~/api/client";
import { queries } from "~/api/queries";
import { readEvents } from "~/api/stream";
import type { Language } from "~/i18n";
import { ASSISTANT_TEXTS } from "~/i18n/assistant";
import { type AssistantMessage, chatReducer, EMPTY_CHAT, fromHistory, type Problem } from "~/lib/chat";

interface Request {
  url: string;
  body: object;
  language: Language;
}

/** Nobody has to sign in before the first answer. Who has no account becomes a guest and can keep everything later. */
export async function ensureAccount(client: QueryClient, language: Language): Promise<void> {
  if (await client.ensureQueryData(queries.account())) return;
  const guest = await api.post("/api/v1/auth/guest", { query: { locale: language } });
  client.setQueryData(queries.account().queryKey, guest);
}

let messages = 0;
/** crypto.randomUUID needs https, and the app also runs in local networks without it. */
function localId(): string {
  messages += 1;
  return `local-${messages}`;
}

function asProblem(error: unknown): Problem {
  const isLimit = error instanceof ApiError && error.status === 429;
  return { kind: isLimit ? "limit" : "failed", detail: (error as Error).message };
}

/** One conversation with its connection to the API. `onSaved` runs when the server knows the conversation. */
export function useChat(onSaved: (conversationId: string) => void) {
  const client = useQueryClient();
  const [chat, dispatch] = useReducer(chatReducer, EMPTY_CHAT);
  const running = useRef<AbortController | null>(null);
  const last = useRef<Request | null>(null);

  useEffect(() => () => running.current?.abort(), []);

  function begin(): AbortController {
    running.current?.abort();
    running.current = new AbortController();
    return running.current;
  }

  async function follow(request: Request) {
    const { signal } = begin();
    last.current = request;
    let saved = "";
    let isComplete = false;
    try {
      await ensureAccount(client, request.language);
      const response = await send("post", request.url, request.body, signal);
      if (!response.body) throw new Error(ASSISTANT_TEXTS[request.language].interrupted);
      for await (const event of readEvents(response.body)) {
        if (signal.aborted) return;
        dispatch(event);
        if (event.event === "answer" || event.event === "approval") saved = event.data.conversation_id;
        isComplete ||= saved !== "" || event.event === "error";
      }
      if (!isComplete) throw new Error(ASSISTANT_TEXTS[request.language].interrupted);
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) {
        await client.invalidateQueries({ queryKey: queries.account().queryKey });
      }
      dispatch({ event: "fail", problem: asProblem(error) });
    } finally {
      // An approved statement also changes the documents, and a stopped question is in the history as well.
      for (const queryKey of [["conversations"], ["conversation"], ["my"]]) {
        void client.invalidateQueries({ queryKey });
      }
    }
    if (saved && !signal.aborted) onSaved(saved);
  }

  /** `shown` is what the user sees as the own message. A tap or a document can say something without words. */
  function ask(
    question: Schema["Question"] & { language: Language },
    shown = question.question ?? "",
    isNew = false,
  ) {
    const { question: text = "", language, spoken = false, document = "" } = question;
    const id = localId();
    dispatch({ event: "ask", message: { role: "user", id, text: shown, spoken, document } });
    const conversation = isNew ? "" : chat.conversationId;
    const body = { ...question, question: text, conversation_id: conversation || null };
    void follow({ url: "/api/v1/assistant/ask", body, language });
  }

  /** "" starts a new conversation. */
  async function open(conversationId: string) {
    const { signal } = begin();
    last.current = null;
    dispatch({ event: "open", conversationId, messages: [] });
    if (!conversationId) return;
    try {
      const found = await client.fetchQuery({ ...queries.conversation(conversationId), staleTime: 60_000 });
      if (!signal.aborted) dispatch({ event: "open", conversationId, messages: found.map(fromHistory) });
    } catch (error) {
      if (!signal.aborted) dispatch({ event: "fail", problem: asProblem(error) });
    }
  }

  return {
    chat,
    ask,
    open,

    decide(approved: boolean, language: Language) {
      dispatch({ event: "decide" });
      const url = `/api/v1/assistant/conversations/${chat.conversationId}/decision`;
      void follow({ url, body: { approved }, language });
    },

    retry(language: Language) {
      const question = chat.messages.at(-1);
      if (!question) return void open(chat.conversationId); // the conversation itself did not load
      const request = last.current ?? {
        url: "/api/v1/assistant/ask",
        body: { question: question.text, language, conversation_id: chat.conversationId || null },
        language,
      };
      dispatch({ event: "retry" });
      void follow(request);
    },

    stop() {
      running.current?.abort();
      dispatch({ event: "fail", problem: { kind: "stopped", detail: "" } });
    },

    async rate({ id, rating: before }: AssistantMessage, rating: 1 | -1) {
      dispatch({ event: "rate", id, rating });
      try {
        await api.put("/api/v1/assistant/messages/{message_id}/feedback", {
          path: { message_id: id },
          body: { rating },
        });
        await client.invalidateQueries({ queryKey: ["conversation"] });
      } catch {
        dispatch({ event: "rate", id, rating: before }); // the thumb shows what is saved
      }
    },
  };
}
