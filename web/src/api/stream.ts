/** The assistant answers with server-sent events. EventSource only supports GET, so we read the stream ourselves. */

import type { Schema } from "./client";

export type FinalAnswer = Schema["AnswerDetails"] & {
  text: string;
  conversation_id: string;
  message_id: string;
};

/** A discriminated union: after a check of `event`, TypeScript knows the type of `data`. */
export type AssistantEvent =
  | { event: "step"; data: Schema["Step"] }
  | { event: "case"; data: { case: Schema["Case"] } }
  | { event: "result"; data: Schema["ToolResult"] }
  | { event: "token"; data: { text: string } }
  | { event: "restart"; data: Record<string, never> }
  | { event: "notice"; data: { removed: string[] } }
  | {
      event: "approval";
      data: { conversation_id: string; kind: "statement"; content: Schema["StatementContent"] };
    }
  | { event: "answer"; data: FinalAnswer }
  | { event: "error"; data: { detail: string } };

const KNOWN = new Set([
  "step",
  "case",
  "result",
  "token",
  "restart",
  "notice",
  "approval",
  "answer",
  "error",
] satisfies AssistantEvent["event"][] as string[]);

export function parseEvent(block: string): AssistantEvent | null {
  let event = "";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
  }
  // Unknown events are ignored, so that a newer server does not break an older page.
  return KNOWN.has(event) ? ({ event, data: JSON.parse(data.join("\n") || "{}") } as AssistantEvent) : null;
}

export async function* readEvents(
  body: ReadableStream<Uint8Array<ArrayBuffer>>,
): AsyncGenerator<AssistantEvent> {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += value;
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      const event = parseEvent(block);
      if (event) yield event;
    }
  }
}
