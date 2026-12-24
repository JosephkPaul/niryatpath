/** The state of a conversation. A pure function turns each event into the next state, so it is easy to test. */

import type { Schema } from "~/api/client";
import type { AssistantEvent, FinalAnswer } from "~/api/stream";

export interface UserMessage {
  role: "user";
  id: string;
  text: string;
  spoken: boolean;
  /** Name of the file that the user showed, or "". */
  document: string;
}

export interface AssistantMessage {
  role: "assistant";
  id: string;
  text: string;
  details: Schema["AnswerDetails"] | null;
  rating: number | null;
}

export type ChatMessage = UserMessage | AssistantMessage;

/** What is visible of an answer before it is complete. */
export interface Run {
  steps: Schema["Step"][];
  results: Schema["ToolResult"][];
  draft: string;
}

export interface Problem {
  kind: "stopped" | "failed" | "limit";
  detail: string;
}

export interface ChatState {
  conversationId: string;
  messages: ChatMessage[];
  /** The answer in progress. It also stays while a document waits for approval, so that its cards stay visible. */
  run: Run | null;
  case: Schema["Case"] | null;
  approval: Schema["StatementContent"] | null;
  hasRemoved: boolean;
  problem: Problem | null;
}

export type ChatAction =
  | AssistantEvent
  | { event: "ask"; message: UserMessage }
  | { event: "retry" }
  | { event: "decide" }
  | { event: "fail"; problem: Problem }
  | { event: "open"; conversationId: string; messages: ChatMessage[] }
  | { event: "rate"; id: string; rating: number | null };

const EMPTY_RUN: Run = { steps: [], results: [], draft: "" };

export const EMPTY_CHAT: ChatState = {
  conversationId: "",
  messages: [],
  run: null,
  case: null,
  approval: null,
  hasRemoved: false,
  problem: null,
};

/** While a document waits for approval, it is the user's turn. */
export function isBusy(state: ChatState): boolean {
  return state.run !== null && state.approval === null;
}

export function fromHistory({ role, id, text, spoken, document, details, rating }: Schema["MessageInfo"]) {
  const message: ChatMessage =
    role === "user"
      ? { role, id, text, spoken: spoken ?? false, document: document ?? "" }
      : { role, id, text, details, rating };
  return message;
}

function fromAnswer({ message_id, text, conversation_id: _, ...details }: FinalAnswer): AssistantMessage {
  return { role: "assistant", id: message_id, text, details, rating: null };
}

/** A step that reports again replaces its earlier line. */
function withStep(steps: Schema["Step"][], step: Schema["Step"]): Schema["Step"][] {
  return steps.some(({ id }) => id === step.id)
    ? steps.map((known) => (known.id === step.id ? step : known))
    : [...steps, step];
}

function lastCase(messages: ChatMessage[]): Schema["Case"] | null {
  const answer = messages.findLast((message) => message.role === "assistant" && message.details?.case);
  return answer?.role === "assistant" ? (answer.details?.case ?? null) : null;
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  const run = state.run ?? EMPTY_RUN;
  switch (action.event) {
    case "ask":
      return {
        ...state,
        messages: [...state.messages, action.message],
        run: EMPTY_RUN,
        approval: null,
        hasRemoved: false,
        problem: null,
      };
    case "retry":
      return { ...state, run: EMPTY_RUN, problem: null };
    case "decide":
      return { ...state, run, approval: null, problem: null };
    case "step":
      return { ...state, run: { ...run, steps: withStep(run.steps, action.data) } };
    case "case":
      return { ...state, case: action.data.case };
    case "result":
      return { ...state, run: { ...run, results: [...run.results, action.data] } };
    case "token":
      return { ...state, run: { ...run, draft: run.draft + action.data.text } };
    case "restart": // The answer failed its check and is written again.
      return { ...state, run: { ...run, draft: "" } };
    case "notice":
      return { ...state, hasRemoved: action.data.removed.length > 0 };
    case "approval":
      return {
        ...state,
        conversationId: action.data.conversation_id,
        run: { ...run, draft: "" },
        approval: action.data.content,
      };
    case "answer":
      return {
        ...state,
        conversationId: action.data.conversation_id,
        messages: [...state.messages, fromAnswer(action.data)],
        run: null,
        case: action.data.case ?? state.case,
      };
    case "error":
      return { ...state, run: null, problem: { kind: "failed", detail: action.data.detail } };
    case "fail":
      return { ...state, run: null, problem: action.problem };
    case "open":
      return {
        ...EMPTY_CHAT,
        conversationId: action.conversationId,
        messages: action.messages,
        case: lastCase(action.messages),
        // The page was closed before the answer came.
        problem: action.messages.at(-1)?.role === "user" ? { kind: "stopped", detail: "" } : null,
      };
    case "rate":
      return {
        ...state,
        messages: state.messages.map((message) =>
          message.id === action.id && message.role === "assistant"
            ? { ...message, rating: action.rating }
            : message,
        ),
      };
  }
}

/** Messages in groups that start with a message of the user. The page shows the last group from its top. */
export function turnsOf(messages: ChatMessage[]): ChatMessage[][] {
  const turns: ChatMessage[][] = [];
  for (const message of messages) {
    const last = turns.at(-1);
    if (message.role === "user" || !last) turns.push([message]);
    else last.push(message);
  }
  return turns;
}
