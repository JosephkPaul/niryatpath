/**
 * Runs the longest parts of our code once before the first request. JavaScript is slow until the engine has compiled it, and a
 * request has only ten milliseconds of computing time. The start of the Worker has its own limit of one second.
 */

import { checkAnswer } from "./check.ts";
import { guarded } from "./guard.ts";
import { readStream } from "./models.ts";
import { factMessages } from "./prompt.ts";
import type { Hit } from "./search.ts";

const RULE =
  "The exporter shall keep the records for at least five years, or 12 months for goods below EUR 1,000 of heading 0901 21 00. ";
const hit: Hit = {
  file_id: "",
  file_name: "Law.pdf",
  page: 1,
  heading: "Article 1",
  text: RULE.repeat(8),
  boxes: [],
  scanned: false,
  url: "",
  is_named: false,
  next: RULE,
};
const hits = Array.from({ length: 10 }, () => hit);
const words = "Exporters keep them for five years [1]. Below EUR 1,000 it is 12 months [2]. "
  .repeat(8)
  .split(/(?= )/);
const stream = words
  .map((content) => `data: ${JSON.stringify({ choices: [{ delta: { content } }] })}\n\n`)
  .join("");

for (let round = 0; round < 10; round += 1) {
  const read = hits.map((one) => guarded(one).read);
  const messages = factMessages("How long?", read, []);
  const { text } = readStream(stream);
  checkAnswer(
    text,
    read.map((one) => one.text),
    messages.at(-1)?.content.slice(0, 100) ?? "",
  );
}
