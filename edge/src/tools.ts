/** The way to the Python API and the Java rules engine on Render. Both sleep after 15 quiet minutes. */

import type { ToolState } from "../../web/src/files/contract.ts";
import type { Env } from "./env.ts";
import { notFound, Problem, within } from "./http.ts";

const PATIENCE = 5000;

async function isAwake(url: string): Promise<boolean> {
  try {
    const answer = await fetch(url, { signal: AbortSignal.timeout(PATIENCE), redirect: "manual" });
    await answer.body?.cancel();
    return answer.ok;
  } catch {
    return false; // the request itself wakes the program up, so the next question may have a better answer
  }
}

/** Wakes both programs at the same time, and says whether they are ready. The page asks again until they are. */
export async function toolState(env: Env): Promise<ToolState> {
  const states = await Promise.all([
    isAwake(`${env.API_URL}/healthz`),
    isAwake(`${env.ENGINE_URL}/actuator/health/readiness`),
  ]);
  return { ready: states.every(Boolean) };
}

const PASSED_ON = ["accept", "accept-language", "content-type", "cookie", "x-niryat-client"];

/** Hands a request to the Python API. The key proves that it comes from here and not from somebody else. */
export async function passOn(request: Request, env: Env): Promise<Response> {
  const { pathname, search } = new URL(request.url);
  // Accounts live here at the edge. The API must not open a second door.
  // It reads "auth%2Fguest" like "auth/guest", and none of its real addresses needs such a sign.
  if (pathname.includes("%") || /^\/api\/v1\/auth\/(?!me\/business$)/.test(pathname))
    throw notFound("address");
  const headers = new Headers({ "x-niryat-edge": env.EDGE_KEY });
  for (const name of PASSED_ON) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  headers.set("x-forwarded-for", request.headers.get("cf-connecting-ip") ?? "local");
  let answer: Response;
  try {
    const sent = fetch(`${env.API_URL}${pathname}${search}`, {
      method: request.method,
      headers,
      body: request.body,
      redirect: "manual",
    });
    answer = await within(50, sent, "The Python API");
  } catch {
    throw starting();
  }
  // Render itself answers with a page of its own while a program starts.
  const isFromRender = answer.status >= 500 && !answer.headers.get("content-type")?.includes("json");
  if (isFromRender) throw starting();
  return answer;
}

const starting = () =>
  new Problem(
    503,
    "starting",
    "The tools are starting. This takes about two minutes. Please try again then.",
  );
