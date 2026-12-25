/**
 * Many people at once: does the app stay quick, and does everybody see only their own files?
 *
 *   node dev/load.ts --people 10 --seconds 20
 *
 * It starts its own copy of the app with made-up models, so it shows what our code and the database need. The real models need
 * several seconds more. It never talks to the live app.
 */

import { parseArgs } from "node:util";
import type { FileList } from "../../web/src/files/contract.ts";
import { ask, type Guest, ok, passage, startApp, upload } from "../tests/app.ts";

const { values: options } = parseArgs({
  options: { people: { type: "string", default: "10" }, seconds: { type: "string", default: "20" } },
});
const [people, seconds] = [Number(options.people), Number(options.seconds)];

const times = new Map<string, number[]>();
const mistakes: string[] = [];

async function timed<T>(name: string, work: () => Promise<T>): Promise<T | undefined> {
  const start = performance.now();
  try {
    const result = await work();
    times.set(name, [...(times.get(name) ?? []), performance.now() - start]);
    return result;
  } catch (error) {
    mistakes.push(`${name}: ${String(error).slice(0, 200)}`);
  }
}

/** What a person does: look at the files, ask, and read an old conversation. Then think for a moment. */
async function use(guest: Guest, name: string, until: number): Promise<void> {
  await upload(guest, `${name}.pdf`, [passage(1, `The secret word of ${name} is ${name}-42.`)]);
  while (performance.now() < until) {
    const list = await timed("list of files", () => ok<FileList>(guest.call("GET", "files")));
    if (list?.files.some((file) => file.name !== `${name}.pdf`)) mistakes.push(`${name} sees other files`);
    const reply = await timed("question", () => ask(guest, "What is the secret word?"));
    if (reply && !reply.answer.text.includes(`${name}-42`))
      mistakes.push(`${name} read: ${reply.answer.text}`);
    await timed("conversations", () => ok(guest.call("GET", "questions")));
    await new Promise((resolve) => setTimeout(resolve, Math.random() * 500));
  }
}

const app = await startApp();
try {
  // The daily limits are for people. Here they would only stop the test.
  const lift = setInterval(() => app.local.db.exec("DELETE FROM counters").catch(() => {}), 500);
  const names = Array.from({ length: people }, (_, index) => `Person${index}`);
  const guests = await Promise.all(names.map((name) => app.join(name)));
  const until = performance.now() + seconds * 1000;
  await Promise.all(guests.map((guest, index) => use(guest, names[index] ?? "", until)));
  clearInterval(lift);
} finally {
  await app.close();
}

const at = (sorted: number[], share: number) => sorted[Math.ceil(share * sorted.length) - 1] ?? 0;
console.log(`${people} people at once for ${seconds} seconds, times in milliseconds`);
console.table(
  Object.fromEntries(
    [...times].map(([name, all]) => {
      const sorted = all.sort((a, b) => a - b);
      const [half, most, nearlyAll] = [at(sorted, 0.5), at(sorted, 0.95), at(sorted, 0.99)].map(Math.round);
      return [name, { requests: sorted.length, half, "95 %": most, "99 %": nearlyAll }];
    }),
  ),
);
console.log(
  mistakes.length === 0
    ? "No mistakes."
    : `${mistakes.length} mistakes:\n${mistakes.slice(0, 10).join("\n")}`,
);
process.exit(mistakes.length === 0 ? 0 : 1);
