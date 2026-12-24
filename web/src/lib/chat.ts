/** The state of a conversation. A pure function turns each event into the next state, so it is easy to test. */

import type { Schema } from "~/api/client";
import type { AssistantEvent, FinalAnswer } from "~/api/stream";

export type ChatMessage =
  | { role: "user"; id: string; text: string }
  | {
      role: "assistant";
      id: string;
      text: string;
      details: Schema["AnswerDetails"] | null;
      rating: number | null;
    };

export interface ChatState {
  conversationId: string;
  messages: ChatMessage[];
  /** The step the assistant works on, or "" when it is idle. */
  step: string;
  draft: string;
  removed: string[];
  approval: Schema["StatementContent"] | null;
  error: string;
}

export type ChatAction =
  | AssistantEvent
  | { event: "ask"; question: string; id: string }
  | { event: "decide" }
  | { event: "open"; conversationId: string; messages: ChatMessage[] }
  | { event: "rate"; id: string; rating: number };

export const EMPTY_CHAT: ChatState = {
  conversationId: "",
  messages: [],
  step: "",
  draft: "",
  removed: [],
  approval: null,
  error: "",
};

function asMessage({ message_id, text, conversation_id: _, ...details }: FinalAnswer): ChatMessage {
  return { role: "assistant", id: message_id, text, details, rating: null };
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.event) {
    case "ask":
      return {
        ...state,
        messages: [...state.messages, { role: "user", id: action.id, text: action.question }],
        step: "plan",
        draft: "",
        removed: [],
        approval: null,
        error: "",
      };
    case "decide":
      return { ...state, step: "write", approval: null, error: "" };
    case "status":
      return { ...state, step: action.data.step };
    case "token":
      return { ...state, draft: state.draft + action.data.text };
    case "restart": // The answer failed its check and is written again.
      return { ...state, draft: "" };
    case "notice":
      return { ...state, removed: action.data.removed };
    case "approval":
      return {
        ...state,
        conversationId: action.data.conversation_id,
        step: "",
        draft: "",
        approval: action.data.content,
      };
    case "answer":
      return {
        ...state,
        conversationId: action.data.conversation_id,
        messages: [...state.messages, asMessage(action.data)],
        step: "",
        draft: "",
      };
    case "error":
      return { ...state, step: "", draft: "", error: action.data.detail };
    case "open":
      return { ...EMPTY_CHAT, conversationId: action.conversationId, messages: action.messages };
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
