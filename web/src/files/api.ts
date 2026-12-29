/** The calls to the service in `edge/`. The types are shared with it, so both sides always fit together. */

import { queryOptions } from "@tanstack/react-query";
import { readBlocks } from "~/api/blocks";
import { send } from "~/api/client";
import type {
  ChatChoice,
  FileAnswer,
  FileConversation,
  FileList,
  FileSource,
  FreeService,
  NewFile,
  OwnFile,
  Passage,
  Person,
  Question,
  ToolState,
  UploadTicket,
} from "./contract";

const API = "/api/v1/";

async function read<T>(method: "get" | "post" | "delete", path: string, body?: unknown): Promise<T> {
  const response = await send(method, API + path, body);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export const files = {
  create: (file: NewFile) => read<UploadTicket>("post", "files", file),
  again: (id: string) => read<UploadTicket>("post", `files/${id}/upload`),
  addPassages: (id: string, start: number, passages: Passage[]) =>
    read<{ passages: number }>("post", `files/${id}/passages`, { start, passages }),
  finish: (id: string, passages: number) => read<OwnFile>("post", `files/${id}/ready`, { passages }),
  open: (id: string) => read<{ file: OwnFile; url: string }>("post", `files/${id}/open`),
  remove: (id: string) => read<void>("delete", `files/${id}`),
  removeConversation: (id: string) => read<void>("delete", `questions/${id}`),
};

export const people = {
  sendCode: (email: string) => read<void>("post", "sign-in/code", { email }),
  signIn: (email: string, code: string) => read<void>("post", "sign-in", { email, code }),
  signOut: () => read<void>("post", "sign-out"),
  /** Whether our chats may be read. */
  choose: (may_read: boolean) => read<ChatChoice>("post", "choice", { may_read }),
  sawNotice: () => read<ChatChoice>("post", "choice", { has_seen: true }),
  invite: (email: string, name: string) => read<Person>("post", "people", { email, name }),
  sendInvitation: (id: string) => read<void>("post", `people/${id}/invitation`),
  remove: (id: string) => read<void>("delete", `people/${id}`),
};

export const fileQueries = {
  files: () => queryOptions({ queryKey: ["files"], queryFn: () => read<FileList>("get", "files") }),
  conversations: () =>
    queryOptions({ queryKey: ["questions"], queryFn: () => read<FileConversation[]>("get", "questions") }),
  choice: () => queryOptions({ queryKey: ["choice"], queryFn: () => read<ChatChoice>("get", "choice") }),
  people: () => queryOptions({ queryKey: ["people"], queryFn: () => read<Person[]>("get", "people") }),
  /** Every reading asks three services, so it happens only when the operator wants it. */
  services: () =>
    queryOptions({
      queryKey: ["services"],
      queryFn: () => read<FreeService[]>("get", "services"),
      staleTime: 5 * 60_000,
      refetchOnWindowFocus: false,
    }),
  /** Asking wakes the programs up. So ask again until they are ready. */
  tools: () =>
    queryOptions({
      queryKey: ["tools"],
      queryFn: () => read<ToolState>("get", "tools"),
      refetchInterval: (query) => (query.state.data?.ready ? false : 6000),
      staleTime: 10 * 60_000, // they sleep after 15 quiet minutes
    }),
};

export const readConversation = (id: string) => read<FileAnswer[]>("get", `questions/${id}`);

export type AnswerEvent =
  | { event: "sources"; data: FileSource[] }
  | { event: "words"; data: string }
  | { event: "answer"; data: FileAnswer }
  | { event: "error"; data: { detail: string } };

/** The words come in the format of the model, everything else in ours. */
export function parseAnswerEvent(block: string): AnswerEvent | null {
  const event = /^event: ?(.*)$/m.exec(block)?.[1]?.trim();
  const data = /^data: ?(.*)$/m.exec(block)?.[1] ?? "";
  if (event === "sources" || event === "answer" || event === "error")
    return { event, data: JSON.parse(data) };
  if (event || !data || data === "[DONE]") return null;
  const piece = JSON.parse(data);
  const words = piece.choices?.[0]?.delta?.content ?? piece.response;
  return typeof words === "string" && words ? { event: "words", data: words } : null;
}

export async function* askFiles(question: Question, signal: AbortSignal): AsyncGenerator<AnswerEvent> {
  const response = await send("post", `${API}questions`, question, signal);
  if (!response.body) throw new Error("The answer is empty.");
  for await (const block of readBlocks(response.body)) {
    const event = parseAnswerEvent(block);
    if (event) yield event;
  }
}
