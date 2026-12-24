/** Stand-ins for the models of Workers AI: quick made-up ones for tests, and the real open models of Ollama. */

import { createHash } from "node:crypto";
import type { ServerResponse } from "node:http";

interface Input {
  input?: string[];
  query?: string;
  contexts?: { text: string }[];
  top_k?: number;
  messages?: { role: string; content: string }[];
}

/** Answers a call of a model in the format of Workers AI. */
export type Model = (name: string, input: Input, response: ServerResponse) => Promise<void> | void;

export const wordsOf = (text: string) => text.toLowerCase().match(/[a-z0-9]+/g) ?? [];

function sendJson(response: ServerResponse, body: unknown): void {
  response.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(body));
}

/** The shape of the events that Workers AI sends, with all the fields that nobody reads. */
function chunk(content: string, extra: object = {}): string {
  const choices = [{ index: 0, delta: { role: "assistant", content }, logprobs: null, finish_reason: null }];
  const head = {
    id: "chatcmpl-0123456789abcdef0123456789abcdef",
    object: "chat.completion.chunk",
    created: 1,
  };
  return `data: ${JSON.stringify({ ...head, model: "@cf/google/gemma-4-26b-a4b-it", choices, ...extra })}\n\n`;
}

/** Every word points in its own direction, so texts with the same words are close to each other. */
function hashed(text: string, size = 768): number[] {
  const vector = new Array<number>(size).fill(0);
  for (const word of wordsOf(text)) {
    const digest = createHash("md5").update(word).digest();
    const place = digest.readUInt32LE(0) % size;
    vector[place] = (vector[place] ?? 0) + (digest.readUInt8(4) % 2 ? 1 : -1);
  }
  const length = Math.hypot(...vector) || 1;
  // A real vector has a long number in every place, and that is what costs time.
  return vector.map((value, place) => value / length + Math.sin(place + text.length) * 1e-4);
}

function share(question: string[], text: string): number {
  const words = new Set(wordsOf(text));
  return question.filter((word) => words.has(word)).length / Math.max(question.length, 1);
}

/** Writes what `reply` says. The tests decide with it what the model answers. */
export function scriptedModel(reply: (messages: { role: string; content: string }[]) => string): Model {
  return (name, input, response) => {
    if (name.includes("embedding")) {
      return sendJson(response, { data: (input.input ?? []).map((text) => ({ embedding: hashed(text) })) });
    }
    if (name.includes("reranker")) {
      const question = wordsOf(input.query ?? "");
      const scored = (input.contexts ?? []).map(({ text }, id) => ({ id, score: share(question, text) }));
      const best = scored.sort((a, b) => b.score - a.score).slice(0, input.top_k);
      return sendJson(response, { response: best });
    }
    response.writeHead(200, { "content-type": "text/event-stream" });
    const pieces = reply(input.messages ?? []).match(/\S+\s*/g) ?? [];
    for (const piece of pieces) response.write(chunk(piece));
    response.write(chunk("", { usage: { prompt_tokens: 2500, completion_tokens: pieces.length } }));
    response.end("data: [DONE]\n\n");
  };
}

/** Repeats the first sentence of the first passage. */
export const fakeModel = scriptedModel((messages) => {
  const [, passage = ""] =
    /<passage number="1">\n.*\n([\s\S]*?)<\/passage>/.exec(messages.at(-1)?.content ?? "") ?? [];
  return passage ? `${/^[\s\S]*?[.;](?=\s|$)/.exec(passage)?.[0] ?? passage.trim()} [1]` : "NOT_IN_FILES";
});

const OLLAMA = process.env.OLLAMA_URL ?? "http://127.0.0.1:11434";

interface OllamaAnswer {
  embeddings: number[][];
}

async function ollama(path: string, body: object): Promise<Response> {
  const answer = await fetch(`${OLLAMA}${path}`, { method: "POST", body: JSON.stringify(body) });
  if (!answer.ok) throw new Error(`Ollama: ${answer.status} ${await answer.text()}`);
  return answer;
}

/** The smaller relatives of the live models. Ollama has no sorting models, so the closest meaning wins. */
export function ollamaModel(writer: string, embedder: string): Model {
  const embed = async (input: string[]): Promise<number[][]> =>
    (await (await ollama("/api/embed", { model: embedder, input, truncate: true })).json<OllamaAnswer>())
      .embeddings;
  return async (name, input, response) => {
    if (name.includes("embedding")) {
      const vectors = await embed(input.input ?? []);
      return sendJson(response, { data: vectors.map((embedding) => ({ embedding })) });
    }
    if (name.includes("reranker")) {
      const texts = (input.contexts ?? []).map(({ text }) => text.slice(0, 2000));
      const [question = [], ...vectors] = await embed([input.query ?? "", ...texts]);
      const score = (vector: number[]) =>
        vector.reduce((sum, value, i) => sum + value * (question[i] ?? 0), 0);
      const scored = vectors.map((vector, id) => ({ id, score: score(vector) }));
      return sendJson(response, { response: scored.sort((a, b) => b.score - a.score).slice(0, input.top_k) });
    }
    const answer = await ollama("/v1/chat/completions", {
      ...input,
      model: writer,
      reasoning_effort: "none",
    });
    response.writeHead(200, { "content-type": "text/event-stream" });
    for await (const piece of answer.body ?? []) response.write(piece);
    response.end();
  };
}
