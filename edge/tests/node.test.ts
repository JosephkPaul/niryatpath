/** The release asks the models from Node before it changes anything, so the code for the Worker has to run there too. */

import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { setTimeout as pause } from "node:timers/promises";
import { expect, test } from "vitest";
import "../dev/node-streams.ts";
import type { Env } from "../src/env.ts";
import { Models } from "../src/models.ts";

test("the writer can be asked from a script", async () => {
  const words = "New Delhi is the capital of India. ".repeat(20).split(/(?<= )/);
  const server = createServer(async (_, response) => {
    for (const content of words) {
      response.write(`data: ${JSON.stringify({ choices: [{ delta: { content } }] })}\n\n`);
      await pause(2);
    }
    response.end("data: [DONE]\n\n");
  }).listen(0);
  const AI = { run: () => fetch(`http://127.0.0.1:${(server.address() as AddressInfo).port}`) };
  const models = new Models({ AI } as unknown as Env);
  let shown = "";
  const { text, isComplete } = await models.write([{ role: "user", content: "?" }], 20, async (events) => {
    shown += events;
  });
  server.close();
  expect({ text, isComplete }).toEqual({ text: words.join(""), isComplete: true });
  expect(shown).toMatch(/^data: .*\[DONE\]\n\n$/s);
});
