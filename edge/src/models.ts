/** The open models on Workers AI. Locally, dev/local.ts answers in the same format. */

import type { Env } from "./env.ts";
import { within } from "./http.ts";

/** Prices in "neurons" for a million tokens: https://developers.cloudflare.com/workers-ai/platform/pricing/ */
const WRITER = { name: "@cf/google/gemma-4-26b-a4b-it", input: 9091, output: 27_273 };
const EMBEDDER = { name: "@cf/google/embeddinggemma-2", input: 154 };
const SORTER = { name: "@cf/baai/bge-reranker-base", input: 283 };

export const LONGEST_ANSWER = 1200;
export const LONGEST_ADVICE = 400;
export const LONGEST_SEARCH = 130;

/** Cloudflare itself says that the free units of the day are used up. */
export class OutOfUnits extends Error {}

/** English text has about four characters in a token. Three is on the safe side, also for lists of codes. */
export const tokens = (length: number) => Math.ceil(length / 3);
export const embeddingUnits = (read: number) => (read * EMBEDDER.input) / 1e6;
export const sortingUnits = (read: number) => (read * SORTER.input) / 1e6;
export const writingUnits = (read: number, written: number) =>
  (read * WRITER.input + written * WRITER.output) / 1e6;

export interface Message {
  role: "system" | "user" | "assistant";
  content: string;
}

interface SortedTexts {
  response?: { id: number; score: number }[];
  /** Some answers come in the envelope of the REST API. */
  result?: SortedTexts;
}

export class Models {
  readonly #env: Env;

  constructor(env: Env) {
    this.#env = env;
  }

  /** Asks a second time after a failure, because a model that is busy for a moment is no reason to lose a question. */
  async #run(model: string, input: Record<string, unknown>): Promise<Response> {
    try {
      return await this.#try(model, input);
    } catch (error) {
      if (error instanceof OutOfUnits) throw error;
      console.warn("model_asked_again", String(error).slice(0, 200));
      await new Promise((resolve) => setTimeout(resolve, 700));
      return this.#try(model, input);
    }
  }

  async #try(model: string, input: Record<string, unknown>): Promise<Response> {
    const { AI, LOCAL_URL } = this.#env;
    const sent: Promise<Response> = LOCAL_URL
      ? fetch(`${LOCAL_URL}/ai/${model}`, { method: "POST", body: JSON.stringify(input) })
      : (AI as Ai).run(model as keyof AiModels, input as never, { returnRawResponse: true });
    const answer = await within(60, sent, model);
    if (answer.ok) return answer;
    const reason = await answer.text();
    // "3036: You have used up your daily free allocation of 10,000 neurons."
    if (/\b3036\b|daily free allocation/i.test(reason)) throw new OutOfUnits();
    throw new Error(`${model} failed: ${answer.status} ${reason.slice(0, 200)}`);
  }

  /** The words around the text are the ones that the model was trained with. */
  embedPassages(passages: { title: string; text: string }[]): Promise<string[]> {
    return this.#embed(passages.map(({ title, text }) => `title: ${title || "none"} | text: ${text}`));
  }

  embedQuestions(questions: string[]): Promise<string[]> {
    return this.#embed(questions.map((question) => `task: search result | query: ${question}`));
  }

  /**
   * Vectors in the notation of pgvector: "[0.1,0.2]". JSON writes them in the same way, so they are cut out as they are.
   * To read and write 768 numbers for each passage would cost most of the computing time that we have.
   */
  async #embed(input: string[]): Promise<string[]> {
    const raw = await (await this.#run(EMBEDDER.name, { input })).text();
    const vectors = raw.match(/(?<="embedding":\s*)\[[^\]]*\]/g) ?? [];
    if (vectors.length !== input.length) throw new Error("The model left out a text.");
    return vectors;
  }

  /** The places of the best texts in the list, the best one first. */
  async sort(question: string, texts: string[], count: number): Promise<number[]> {
    const contexts = texts.map((text) => ({ text }));
    const input = { query: question, contexts, top_k: count };
    const body = await (await this.#run(SORTER.name, input)).json<SortedTexts>();
    const response = body.response ?? body.result?.response ?? [];
    return response.sort((a, b) => b.score - a.score).map(({ id }) => id);
  }

  /** Server-sent events in the format of OpenAI. */
  async write(messages: Message[], longest = LONGEST_ANSWER): Promise<ReadableStream<Uint8Array>> {
    const answer = await this.#run(WRITER.name, {
      messages,
      stream: true,
      stream_options: { include_usage: true },
      max_completion_tokens: longest,
      temperature: 0.1,
      chat_template_kwargs: { enable_thinking: false },
    });
    if (!answer.body) throw new Error("The model sent nothing.");
    return answer.body;
  }
}

export interface Written {
  text: string;
  /** False if the model reached its longest answer, or the connection broke. */
  isComplete: boolean;
  usage: { prompt_tokens: number; completion_tokens: number } | null;
}

const PIECE = /"(?:content|response)":"((?:[^"\\]|\\.)*)"/g;

/**
 * Puts the pieces of a finished stream together. An answer has a thousand events, so they are not read one by one as
 * JSON: the texts are cut out, joined, and then read once.
 */
export function readStream(raw: string): Written {
  const text = JSON.parse(`"${Array.from(raw.matchAll(PIECE), ([, piece]) => piece).join("")}"`);
  const last = raw.slice(raw.lastIndexOf('"usage":{')).match(/^"usage":(\{[^}]*)/)?.[1];
  const count = (name: string) => Number(new RegExp(`"${name}":\\s*(\\d+)`).exec(last ?? "")?.[1] ?? 0);
  const usage = last
    ? { prompt_tokens: count("prompt_tokens"), completion_tokens: count("completion_tokens") }
    : null;
  const reason = /"finish_reason":\s*"(\w+)"/.exec(raw.slice(raw.lastIndexOf('"finish_reason":"')))?.[1];
  const isComplete = reason ? reason !== "length" : raw.includes("[DONE]");
  return { text, isComplete, usage };
}
