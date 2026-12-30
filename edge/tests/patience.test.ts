/** Words come while they are written, and a call that hangs does not stop an answer. */

import { setTimeout as pause } from "node:timers/promises";
import { afterAll, beforeAll, beforeEach, expect, test } from "vitest";
import { type Model, scriptedModel } from "../dev/models.ts";
import { type App, ask, type Guest, passage, startApp, upload } from "./app.ts";

const FACTS = "The exporter shall keep the records for at least three years [1].";
const ADVICE = "- Scan every paper on the day of the shipment.\n\nWhat do you sell?\n\n> Shoes\n> Tea";
const QUESTION = "How long do I keep the records?";
const WHOLE = `The exporter shall keep the records for at least three years [1].\n\n---\n\n${ADVICE}`;

let app: App;
let asha: Guest;
beforeAll(async () => {
  app = await startApp({ PATIENCE: "1" });
}, 60_000);
afterAll(() => app.close());

beforeEach(async () => {
  await app.local.db.exec("DELETE FROM files; DELETE FROM users; DELETE FROM counters;");
  asha = await app.join("Asha");
  await upload(asha, "Law.pdf", [
    passage(3, "The exporter shall keep the records for at least three years."),
  ]);
});

/** The first call with each instruction goes to `hanging`. */
function hangsOnce(hanging: Model): Model {
  const good = scriptedModel(() => FACTS, { advice: ADVICE, searchWords: "records", choice: "1" });
  const seen = new Set<string>();
  return (name, input, response) => {
    const rules = input.messages?.[0]?.content;
    if (rules === undefined || seen.has(rules)) return good(name, input, response);
    seen.add(rules);
    return hanging(name, input, response);
  };
}

test("the first words are there long before the last ones", async () => {
  app.model.current = scriptedModel(() => `${FACTS} `.repeat(16), { advice: ADVICE, pace: 15 });
  const response = await asha.call("POST", "questions", { question: QUESTION, official: false });
  const times: number[] = [];
  for await (const part of response.body ?? []) {
    if (new TextDecoder().decode(part).includes('"content":')) times.push(performance.now());
  }
  expect(times.length).toBeGreaterThan(2);
  expect((times.at(-1) ?? 0) - (times[0] ?? 0)).toBeGreaterThan(1000);
}, 20_000);

test("a call that never begins is asked again", async () => {
  app.model.current = hangsOnce(() => pause(20_000, undefined, { ref: false }));
  const { answer } = await ask(asha, QUESTION);
  expect(answer).toMatchObject({ outcome: "answered", text: WHOLE });
}, 30_000);

test("a call that stops in the middle is asked again, and nobody reads the beginning twice", async () => {
  const half = scriptedModel(() => "The exporter shall keep", { advice: "- Scan every" });
  app.model.current = hangsOnce((name, input, response) => {
    // Everything of the scripted model except its end.
    response.end = () => response;
    return half(name, input, response);
  });
  const response = await asha.call("POST", "questions", { question: QUESTION, official: false });
  const raw = await response.text();
  expect(raw.match(/"content":"exporter /g)).toHaveLength(1);
  expect(JSON.parse(/event: answer\ndata: (.*)/.exec(raw)?.[1] ?? "{}")).toMatchObject({ text: WHOLE });
}, 30_000);
