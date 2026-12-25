/**
 * Does Cloudflare really run the three models? The app goes on without the sorting model, so nobody notices when it is missing:
 * one was in Cloudflare's list, but every call failed. That is why the release stops here if a model does not answer.
 *
 *   CLOUDFLARE_ACCOUNT_ID=... CLOUDFLARE_AI_TOKEN=... node dev/check-models.ts
 */

import type { Env } from "../src/env.ts";
import { Models, readStream } from "../src/models.ts";

const { CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_AI_TOKEN, DATABASE_URL } = process.env;
/** Workers AI from outside of a Worker. */
const AI = {
  run: (model: string, input: object) =>
    fetch(`https://api.cloudflare.com/client/v4/accounts/${CLOUDFLARE_ACCOUNT_ID}/ai/run/${model}`, {
      method: "POST",
      headers: { authorization: `Bearer ${CLOUDFLARE_AI_TOKEN}`, "content-type": "application/json" },
      body: JSON.stringify(input),
    }),
};
export const env = { AI, DATABASE_URL } as unknown as Env;
export const models = new Models(env);

const question = "How long must an exporter keep the records?";
const texts = [
  "Cotton shirts are washed at 30 degrees.",
  "The exporter shall keep all records for five years.",
];
const [vectors, order, stream] = await Promise.all([
  models.embedQuestions([question]),
  models.sort(question, texts, texts.length),
  models.write([{ role: "user", content: "Answer with one word: what is the capital of India?" }], 20),
]);
const { text } = readStream(await new Response(stream).text());
if (JSON.parse(vectors[0] ?? "[]").length !== 768) throw new Error("The vectors do not have 768 numbers.");
if (order[0] !== 1) throw new Error(`The sorting model prefers the wrong text: ${order}`);
if (!/delhi/i.test(text)) throw new Error(`The writer does not answer: ${text}`);
console.log("All three models answer.");
