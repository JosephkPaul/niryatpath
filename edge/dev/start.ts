/**
 * The live version on this computer: http://localhost:8787. Build the pages first: npm run build:live in "web".
 *
 *   npm run dev                                          quick made-up answers
 *   WRITER=gemma4 EMBEDDER=bge-m3 npm run dev            open models of Ollama
 *   API_URL=http://127.0.0.1:8000 ENGINE_URL=http://127.0.0.1:8081 npm run dev     with the programs for duties
 *
 *   DATABASE_URL=postgresql://... npm run dev            the same database as the Python API
 *
 * Sign in as owner@example.com. The code is printed here instead of being sent. With TEMPORARY=1 nothing is kept.
 */

import { startLocal, startOnServer } from "./local.ts";
import { fakeModel, ollamaModel } from "./models.ts";
import { runWrangler } from "./worker.ts";

const { WRITER, EMBEDDER, API_URL, ENGINE_URL, DATABASE_URL, TEMPORARY } = process.env;
const options = {
  folder: `${import.meta.dirname}/../../var/live`,
  port: 8799,
  model: WRITER && EMBEDDER ? ollamaModel(WRITER, EMBEDDER) : fakeModel,
};
const local = DATABASE_URL
  ? await startOnServer(DATABASE_URL, options)
  : await startLocal({ ...options, isTemporary: Boolean(TEMPORARY) });
await local.execute(
  `INSERT INTO users (id, email, password_hash, name, locale, is_active, is_staff, created_at)
    VALUES (gen_random_uuid(), 'owner@example.com', '!', 'Owner', 'en', true, true, now())
    ON CONFLICT (email) DO NOTHING`,
);
runWrangler(8787, 9230, {
  LOCAL_URL: local.url,
  ...(API_URL ? { API_URL } : {}),
  ...(ENGINE_URL ? { ENGINE_URL } : {}),
});
