/**
 * Measures the computing time of a request. The free plan of Cloudflare allows 10 ms.
 *
 *   node dev/measure.ts
 *
 * The profiler of Cloudflare's own runtime watches many requests. Waiting for the database, the storage and the models
 * does not count, here and at Cloudflare.
 */

import { randomUUID } from "node:crypto";
import { setTimeout as pause } from "node:timers/promises";
import { createToken } from "../src/session.ts";
import { startLocal } from "./local.ts";
import { scriptedModel } from "./models.ts";
import { LOCAL_SECRETS, runWrangler } from "./worker.ts";

const [PORT, INSPECTOR] = [8790, 9240];
const PERSON = randomUUID();
const SENTENCE =
  "The exporter keeps the statement on origin and all records for at least 3 years after the export [1]. ";

/** Of the next answer. The longest that we allow has 1,200 tokens, and most have less than a third of that. */
let sentences = 20;
const local = await startLocal({
  folder: "unused",
  isTemporary: true,
  model: scriptedModel(() => SENTENCE.repeat(sentences), {
    searchWords: "record keeping requirements, statement on origin",
    advice: "- Scan the papers on the day of the shipment.\n".repeat(3),
    pace: 15,
  }),
});
await local.db.query("INSERT INTO users VALUES ($1, 'a@b.in', '!', 'Asha', 'en', true, false, now())", [
  PERSON,
]);
const wrangler = runWrangler(PORT, INSPECTOR, { LOCAL_URL: local.url }, true);
const headers = {
  cookie: `niryat_session=${await createToken(PERSON, LOCAL_SECRETS.JWT_SECRET)}`,
  "x-niryat-client": "web",
};

async function call(path: string, body?: unknown): Promise<Response> {
  const answer = await fetch(`http://127.0.0.1:${PORT}/api/v1/${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers,
    body: body === undefined ? null : JSON.stringify(body),
  });
  if (!answer.ok) throw new Error(`${path}: ${answer.status} ${await answer.text()}`);
  return answer;
}

for (let tries = 0; ; tries += 1) {
  if (await call("files").catch(() => null)) break;
  if (tries > 60) throw new Error("The Worker did not start.");
  await pause(500);
}

interface Profile {
  nodes: { id: number; callFrame: { functionName: string } }[];
  samples: number[];
  timeDeltas: number[];
}

/** A connection to the profiler, in the protocol of the Chrome developer tools. */
async function openProfiler() {
  // Wrangler wants to know the page that asks. Only Node.js can set this header, so the types do not know it.
  const options = { headers: { origin: "http://localhost" } } as unknown as string[];
  const socket = new WebSocket(`ws://127.0.0.1:${INSPECTOR}/ws`, options);
  await new Promise((ready, failed) => {
    socket.addEventListener("open", ready);
    socket.addEventListener("close", () => failed(new Error("The profiler refused the connection.")));
  });
  let id = 0;
  return function send<T>(method: string, params: object = {}): Promise<T> {
    id += 1;
    const own = id;
    socket.send(JSON.stringify({ id: own, method, params }));
    return new Promise((ready) => {
      socket.addEventListener("message", function listen({ data }) {
        const answer = JSON.parse(String(data));
        if (answer.id !== own) return;
        socket.removeEventListener("message", listen);
        ready(answer.result);
      });
    });
  };
}
const profiler = await openProfiler();
await profiler("Profiler.enable");
await profiler("Profiler.setSamplingInterval", { interval: 100 });

/** An answer takes seconds, because the model writes it word by word. So five of them come at once. */
async function measure(name: string, count: number, once: () => Promise<unknown>, atOnce = 1): Promise<void> {
  const work = () => Promise.all(Array.from({ length: atOnce }, once));
  const fresh = () => local.db.query("DELETE FROM counters");
  for (let round = 0; round < 10; round += atOnce) await work(); // the first ones compile the code
  await fresh();
  await profiler("Profiler.start");
  for (let round = 0; round < count; round += atOnce) {
    await work();
    if (round % 15 >= 15 - atOnce) await fresh();
  }
  const { profile } = await profiler<{ profile: Profile }>("Profiler.stop");
  const names = new Map(profile.nodes.map((node) => [node.id, node.callFrame.functionName]));
  const byName = new Map<string, number>();
  // The profiler looks only while our code runs, so a long gap between two looks is a wait.
  const usual = profile.timeDeltas.toSorted((a, b) => a - b)[Math.floor(profile.timeDeltas.length / 10)] ?? 0;
  profile.samples.forEach((sample, index) => {
    const at = names.get(sample) ?? "";
    const time = Math.min(profile.timeDeltas[index] ?? 0, usual * 1.5);
    byName.set(at, (byName.get(at) ?? 0) + time / 1000 / count);
  });
  byName.delete("(idle)");
  const total = [...byName.values()].reduce((sum, time) => sum + time, 0);
  const longest = [...byName].sort((a, b) => b[1] - a[1]).slice(0, 5);
  const parts = longest.map(([at, time]) => `${at || "(anonymous)"} ${time.toFixed(1)}`).join(", ");
  console.log(`${name.padEnd(30)} ${total.toFixed(1)} ms   ${parts}`);
}

const passage = (number: number) => ({
  page: (number % 700) + 1,
  heading: `Article ${number}`,
  text: `${number}. ${SENTENCE.repeat(12)}`.slice(0, 1200),
  boxes: [[0.1, 0.1, 0.8, 0.2]],
  scanned: false,
});
const ticket = await (await call("files", { name: "Law.pdf", bytes: 1000, pages: 700 })).json<{
  file: { id: string };
}>();
let start = 0;
await measure("Nothing at all", 60, async () => (await call("sign-out", {})).text());
await measure("List of files", 60, async () => (await call("files")).text());
await measure("12 passages of a new file", 60, async () => {
  const passages = Array.from({ length: 12 }, (_, index) => passage(start + index));
  await (await call(`files/${ticket.file.id}/passages`, { start, passages })).text();
  start += 12;
});
await local.db.query("UPDATE files SET status = 'ready'");
const ask = async () => {
  const answer = await call("questions", { question: "How long do I keep the records?", official: true });
  if (!(await answer.text()).includes("event: answer")) throw new Error("There was no answer.");
};
await measure("Question, usual answer", 30, ask, 5);
sentences = 63;
await measure("Question, longest answer", 30, ask, 5);

wrangler.kill();
await local.close();
process.exit();
