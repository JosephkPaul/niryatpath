/** The open models on Workers AI. Locally, dev/local.ts answers in the same format. */

import type { Env } from "./env.ts";
import { Late, within } from "./http.ts";

/** Prices in "neurons" for a million tokens: https://developers.cloudflare.com/workers-ai/platform/pricing/ */
const WRITER = { name: "@cf/google/gemma-4-26b-a4b-it", input: 9091, output: 27_273 };
const EMBEDDER = { name: "@cf/google/embeddinggemma-2", input: 154 };
const SORTER = { name: "@cf/baai/bge-reranker-base", input: 283 };

export const LONGEST_ANSWER = 1200;
export const LONGEST_ADVICE = 400;
export const LONGEST_SEARCH = 130;

/**
 * Seconds to wait for the first word before a model is asked again. Of 100 calls on 30 December 2026, half began within 0.4 seconds, 9
 * after more than 5, and 3 after more than 40. An answer needs four or five calls, so every third one would have to wait.
 */
const PATIENCE = 5;
/** For the third and last call, and at most for a pause in the middle, where no call hung. */
const LAST_PATIENCE = 45;
/**
 * Bytes that a read waits for, because each read costs computing time. An event has about 300 of them for a single word. The first
 * words come soon, and then about 50 at once.
 */
const [FIRST_READ, NEXT_READ] = [1000, 15_000];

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
  readonly #patience: number;

  constructor(env: Env) {
    this.#env = env;
    this.#patience = Number(env.PATIENCE ?? PATIENCE);
  }

  /** Asks up to three times after a failure or a long silence, because a busy model is no reason to lose a question. */
  async #run<T>(
    model: string,
    input: Record<string, unknown>,
    read: (answer: Response, patience: number) => Promise<T>,
  ): Promise<T> {
    const attempt = async (patience: number) => read(await this.#try(model, input, patience), patience);
    for (let calls = 1; calls < 3; calls += 1) {
      try {
        return await attempt(this.#patience);
      } catch (error) {
        if (error instanceof OutOfUnits) throw error;
        console.warn("model_asked_again", String(error).slice(0, 200));
        if (!(error instanceof Late)) await new Promise((resolve) => setTimeout(resolve, 700));
      }
    }
    return attempt(Math.max(LAST_PATIENCE, this.#patience));
  }

  async #try(model: string, input: Record<string, unknown>, patience: number): Promise<Response> {
    const { AI, LOCAL_URL } = this.#env;
    const sent: Promise<Response> = LOCAL_URL
      ? fetch(`${LOCAL_URL}/ai/${model}`, { method: "POST", body: JSON.stringify(input) })
      : (AI as Ai).run(model as keyof AiModels, input as never, { returnRawResponse: true });
    const answer = await within(patience, sent, model).catch((error) => {
      sent.then((late) => late.body?.cancel()).catch(() => {}); // nobody reads it any more
      throw error;
    });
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
    const raw = await this.#run(EMBEDDER.name, { input }, (answer) => answer.text());
    const vectors = raw.match(/(?<="embedding":\s*)\[[^\]]*\]/g) ?? [];
    if (vectors.length !== input.length) throw new Error("The model left out a text.");
    return vectors;
  }

  /** The places of the best texts in the list, the best one first. */
  async sort(question: string, texts: string[], count: number): Promise<number[]> {
    const contexts = texts.map((text) => ({ text }));
    const input = { query: question, contexts, top_k: count };
    const body = await this.#run(SORTER.name, input, (answer) => answer.json<SortedTexts>());
    const response = body.response ?? body.result?.response ?? [];
    return response.sort((a, b) => b.score - a.score).map(({ id }) => id);
  }

  /**
   * `show` gets the text while it is written, as server-sent events in the format of OpenAI. After a silence in the middle the
   * next call is not shown, because nobody should read a beginning twice.
   */
  async write(
    messages: Message[],
    longest = LONGEST_ANSWER,
    show?: (events: string) => Promise<void>,
  ): Promise<Written & { units: number }> {
    const input = {
      messages,
      stream: true,
      stream_options: { include_usage: true },
      max_completion_tokens: longest,
      temperature: 0.1,
      chat_template_kwargs: { enable_thinking: false },
    };
    let calls = 0;
    let hasBegun = false;
    const raw = await this.#run(WRITER.name, input, ({ body }, patience) => {
      if (!body) throw new Error("The model sent nothing.");
      calls += 1;
      if (!show || hasBegun) return readEvents(body, patience);
      return readEvents(body, patience, (events) => {
        hasBegun = true;
        return show(events);
      });
    });
    const written = readStream(raw);
    const { usage, text } = written;
    const read =
      usage?.prompt_tokens ?? tokens(messages.reduce((sum, { content }) => sum + content.length, 0));
    // A call that stopped has read everything too.
    return {
      ...written,
      units: writingUnits(calls * read, usage?.completion_tokens ?? tokens(text.length)),
    };
  }
}

/**
 * Returns all events, and shows the whole ones while they come. `pipeTo` would need no code of ours, but it keeps the words back
 * until thousands of letters have come together.
 */
async function readEvents(
  stream: ReadableStream<Uint8Array>,
  patience: number,
  show?: (events: string) => Promise<void>,
): Promise<string> {
  const reader = stream.getReader({ mode: "byob" });
  const decoder = new TextDecoder();
  let text = "";
  let shown = 0;
  try {
    for (;;) {
      const least = text || !show ? NEXT_READ : FIRST_READ;
      const next = reader.readAtLeast(least, new Uint8Array(2 * NEXT_READ));
      const { done, value } = await within(
        text ? Math.min(4 * patience, LAST_PATIENCE) : patience,
        next,
        "The writer",
      );
      if (value) text += decoder.decode(value, { stream: true });
      const end = done ? text.length : text.lastIndexOf("\n\n") + 2;
      if (show && end > Math.max(shown, 1)) {
        await show(text.slice(shown, end));
        shown = end;
      }
      if (done) return text;
    }
  } catch (error) {
    reader.cancel().catch(() => {});
    throw error;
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
