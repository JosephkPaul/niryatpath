/** Stand-ins for the models of Workers AI: quick made-up ones for tests, and the real open models of Ollama. */

import { createHash } from "node:crypto";
import type { ServerResponse } from "node:http";
import { setTimeout } from "node:timers/promises";
import { ADVICE_RULES, CHOOSING_RULES, SEARCH_RULES } from "../src/prompt.ts";

interface Input {
  input?: string[];
  /** The small embedding model of the Python API. */
  text?: string[];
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

function smallEmbeddings({ text = [] }: Input, response: ServerResponse): void {
  sendJson(response, { data: text.map((item) => hashed(item, 384)) });
}

type Reply = (messages: { role: string; content: string }[]) => string;

/**
 * Writes what `reply` says, adds `searchWords` to every search, answers `choice` when it has to choose passages, and gives this
 * `advice`. The tests decide with it what the model answers. `pace` is the time for a word in milliseconds.
 */
export function scriptedModel(
  reply: Reply,
  { searchWords = "", choice = "", advice = "", pace = 0 } = {},
): Model {
  return async (name, input, response) => {
    if (name.includes("bge-small")) return smallEmbeddings(input, response);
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
    const messages = input.messages ?? [];
    const scripted = new Map([
      [SEARCH_RULES, searchWords],
      [CHOOSING_RULES, choice],
      [ADVICE_RULES, advice],
    ]);
    const text = scripted.get(messages[0]?.content ?? "") ?? reply(messages);
    const pieces = text.match(/\S+\s*/g) ?? [];
    for (const piece of pieces) {
      response.write(chunk(piece));
      if (pace) await setTimeout(pace);
    }
    const prompt_tokens = messages.at(-1)?.content.includes("<passages>") ? 2500 : 900;
    response.write(chunk("", { usage: { prompt_tokens, completion_tokens: pieces.length } }));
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
/** Address of dev/sorter.py. */
const { SORTER } = process.env;

interface OllamaAnswer {
  embeddings: number[][];
}

async function ollama(path: string, body: object): Promise<Response> {
  const answer = await fetch(`${OLLAMA}${path}`, { method: "POST", body: JSON.stringify(body) });
  if (!answer.ok) throw new Error(`Ollama: ${answer.status} ${await answer.text()}`);
  return answer;
}

/** The smaller relatives of the live models. Ollama has no sorting models: without dev/sorter.py the closest meaning wins. */
export function ollamaModel(writer: string, embedder: string): Model {
  const known = new Map<string, number[]>();
  const embed = async (input: string[]): Promise<number[][]> => {
    const fresh = input.filter((text) => !known.has(text));
    if (fresh.length > 0) {
      const answer = await ollama("/api/embed", { model: embedder, input: fresh, truncate: true });
      const { embeddings } = await answer.json<OllamaAnswer>();
      for (const [index, text] of fresh.entries()) known.set(text, embeddings[index] ?? []);
    }
    return input.map((text) => known.get(text) ?? []);
  };
  return async (name, input, response) => {
    if (name.includes("bge-small")) return smallEmbeddings(input, response);
    if (name.includes("embedding")) {
      const vectors = await embed(input.input ?? []);
      return sendJson(response, { data: vectors.map((embedding) => ({ embedding })) });
    }
    if (name.includes("reranker")) {
      const texts = (input.contexts ?? []).map(({ text }) => text.slice(0, 2000));
      if (SORTER) {
        const body = JSON.stringify({ question: input.query, texts });
        const scores = await (await fetch(SORTER, { method: "POST", body })).json<number[]>();
        const sorted = scores.map((score, id) => ({ id, score })).sort((a, b) => b.score - a.score);
        return sendJson(response, { response: sorted.slice(0, input.top_k) });
      }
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
