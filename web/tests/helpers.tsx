import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { createMemoryRouter, type RouteObject } from "react-router";
import { RouterProvider } from "react-router/dom";
import { vi } from "vitest";
import { LanguageProvider } from "~/i18n";

type Reply = unknown | ((body: unknown) => unknown);

export interface Sent {
  method: string;
  url: string;
  body: unknown;
}

/** Answers requests from a table such as {"GET /api/v1/sectors": []} and remembers what was sent. */
export function fakeApi(replies: Record<string, Reply>): Sent[] {
  const sent: Sent[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    // Recordings and forms arrive as they are, everything else as JSON.
    const body = typeof init.body === "string" ? JSON.parse(init.body) : (init.body ?? undefined);
    sent.push({ method, url, body });
    const reply = replies[`${method} ${url}`];
    if (reply === undefined) return problem(404, "not_found", `No reply for ${method} ${url}`);
    const result = typeof reply === "function" ? reply(body) : reply;
    return result instanceof Response ? result : Response.json(result);
  });
  return sent;
}

export function problem(status: number, code: string, detail: string): Response {
  return Response.json({ type: `/problems/${code}`, status, detail }, { status });
}

/** A stream of server-sent events, as the assistant sends them. */
export function events(...list: [event: string, data: unknown][]): Response {
  return new Response(
    list.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join(""),
  );
}

export function open(path: string, routes: RouteObject[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <QueryClientProvider client={client}>
      <LanguageProvider>
        <RouterProvider router={router} />
      </LanguageProvider>
    </QueryClientProvider>,
  );
  return router;
}
