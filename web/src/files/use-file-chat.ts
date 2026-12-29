/** The conversation about the files. A pure function turns each event into the next state, so it is easy to test. */

import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useReducer, useRef } from "react";
import { ApiError } from "~/api/client";
import { type AnswerEvent, askFiles, fileQueries, readConversation } from "./api";
import { divide, type FileAnswer, type FileSource, NOT_DIRECTLY, NOT_IN_FILES } from "./contract";
import { texts } from "./texts";

export interface Turn {
  /** Of this page only. A saved answer has an id of its own. */
  key: string;
  question: string;
  answer: FileAnswer | null;
}

export interface FileChat {
  conversationId: string;
  turns: Turn[];
  /** What is visible of the answer in progress. */
  running: { draft: string; sources: FileSource[] } | null;
  problem: string;
  isLoading: boolean;
}

export type FileChatAction =
  | AnswerEvent
  | { event: "ask"; key: string; question: string }
  | { event: "retry" }
  | { event: "stop" }
  | { event: "load" }
  | { event: "open"; conversationId: string; answers: FileAnswer[] };

export const EMPTY: FileChat = {
  conversationId: "",
  turns: [],
  running: null,
  problem: "",
  isLoading: false,
};

export function fileChatReducer(state: FileChat, action: FileChatAction): FileChat {
  const running = state.running ?? { draft: "", sources: [] };
  switch (action.event) {
    case "ask": {
      const turn: Turn = { key: action.key, question: action.question, answer: null };
      return { ...state, turns: [...state.turns, turn], running: { draft: "", sources: [] }, problem: "" };
    }
    case "retry":
      return { ...state, running: { draft: "", sources: [] }, problem: "" };
    case "sources":
      return { ...state, running: { ...running, sources: action.data } };
    case "words":
      return { ...state, running: { ...running, draft: running.draft + action.data } };
    case "answer":
      return {
        ...state,
        conversationId: action.data.conversation_id,
        turns: state.turns.with(-1, { ...(state.turns.at(-1) as Turn), answer: action.data }),
        running: null,
      };
    case "error":
      return { ...state, running: null, isLoading: false, problem: action.data.detail };
    case "stop":
      return { ...state, running: null, problem: texts.chat.stopped };
    case "load":
      return { ...EMPTY, isLoading: true };
    case "open":
      return {
        ...EMPTY,
        conversationId: action.conversationId,
        turns: action.answers.map((answer) => ({ key: answer.id, question: answer.question, answer })),
      };
  }
}

/** The word that means "nothing found" comes letter by letter too, and nobody should see it. What follows is still useful. */
function visibleFacts(text: string): string {
  if (NOT_IN_FILES.startsWith(text)) return "";
  if (!text.startsWith(NOT_IN_FILES)) return text;
  const rest = text.replaceAll(NOT_IN_FILES, "").replace(/^[\s.:]+/, "");
  return rest && !NOT_IN_FILES.startsWith(rest) ? `${NOT_DIRECTLY}\n\n${rest}` : "";
}

/** What people may already see of the facts and of the advice. The first dashes of the line between them stay hidden. */
export function visibleDraft(draft: string): [facts: string, advice: string] {
  const [facts, advice] = divide(draft.replace(/(^|\n|NOT_IN_FILES)[ \t]*-{1,2}$/, "$1"));
  return [visibleFacts(facts), advice];
}

export interface Scope {
  file_ids: string[];
  official: boolean;
}

export function useFileChat(onNamed: (conversationId: string) => void) {
  const client = useQueryClient();
  const [chat, dispatch] = useReducer(fileChatReducer, EMPTY);
  const current = useRef<AbortController | null>(null);
  useEffect(() => () => current.current?.abort(), []);

  const start = useCallback(() => {
    current.current?.abort();
    current.current = new AbortController();
    return current.current.signal;
  }, []);

  async function run(question: string, conversation: string, scope: Scope): Promise<void> {
    const signal = start();
    let isAnswered = false;
    try {
      const events = askFiles({ question, conversation_id: conversation || null, ...scope }, signal);
      for await (const event of events) {
        if (signal.aborted) return;
        dispatch(event);
        if (event.event === "error") return;
        if (event.event === "answer") {
          isAnswered = true;
          onNamed(event.data.conversation_id);
        }
      }
      if (!isAnswered) throw new ApiError(0, "offline", texts.chat.broken);
    } catch (error) {
      if (signal.aborted) return;
      const detail = error instanceof ApiError ? error.message : texts.chat.broken;
      dispatch({ event: "error", data: { detail } });
    } finally {
      // The number of questions that are left, and the list of conversations.
      void client.invalidateQueries({ queryKey: fileQueries.files().queryKey });
      void client.invalidateQueries({ queryKey: fileQueries.conversations().queryKey });
    }
  }

  const open = useCallback(
    async (conversationId: string): Promise<void> => {
      const signal = start();
      if (!conversationId) return dispatch({ event: "open", conversationId, answers: [] });
      dispatch({ event: "load" });
      try {
        const answers = await readConversation(conversationId);
        if (!signal.aborted) dispatch({ event: "open", conversationId, answers });
      } catch (error) {
        if (!signal.aborted) dispatch({ event: "error", data: { detail: (error as Error).message } });
      }
    },
    [start],
  );

  return {
    chat,
    open,
    ask(question: string, scope: Scope) {
      dispatch({ event: "ask", key: crypto.randomUUID(), question });
      void run(question, chat.conversationId, scope);
    },
    retry(scope: Scope) {
      const question = chat.turns.at(-1)?.question;
      if (!question) return;
      dispatch({ event: "retry" });
      void run(question, chat.conversationId, scope);
    },
    stop() {
      current.current?.abort();
      dispatch({ event: "stop" });
    },
  };
}
