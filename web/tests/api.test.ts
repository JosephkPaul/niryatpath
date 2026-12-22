import { describe, expect, expectTypeOf, it, vi } from "vitest";
import { ApiError, api, buildUrl, type Schema } from "~/api/client";
import { type AssistantEvent, parseEvent, readEvents } from "~/api/stream";
import { fakeApi } from "./helpers";

describe("client", () => {
  it("fills in the path and leaves out empty filters", () => {
    expect(buildUrl("/products/{code}", { path: { code: "61 09" } })).toBe("/products/61%2009");
    expect(
      buildUrl("/opportunities", { query: { sector: "", sort: "saving", limit: 25, offset: undefined } }),
    ).toBe("/opportunities?sort=saving&limit=25");
  });

  it("knows the result type of every path", () => {
    expectTypeOf(api.get<"/api/v1/products/{code}">).returns.resolves.toEqualTypeOf<
      Schema["ProductDetails"]
    >();
    // @ts-expect-error savings only supports POST
    const wrong = () => api.get("/api/v1/savings");
    expect(wrong).toBeTypeOf("function");
  });

  it("sends the hash that CloudFront needs to sign a request with content", async () => {
    const network = vi.fn(async (_url: string, _init: RequestInit) => Response.json({}));
    vi.stubGlobal("fetch", network);
    await api.post("/api/v1/auth/login", { body: { email: "a@example.com", password: "secret" } });
    await api.get("/api/v1/countries");
    const hashes = network.mock.calls.map(([, init]) =>
      new Headers(init.headers).get("x-amz-content-sha256"),
    );
    // SHA-256 of {"email":"a@example.com","password":"secret"}, calculated by another program
    expect(hashes).toEqual(["5c3a9136bb067849aaaf38f1bccbb5472233ea69bf698098e9f342465e86b34a", null]);
  });

  it("turns problem documents into errors for people", async () => {
    fakeApi({
      "POST /api/v1/auth/login": () =>
        Response.json(
          {
            type: "/problems/invalid_input",
            detail: "Some fields are missing or wrong.",
            errors: [{ field: "email", message: "Not an email" }],
          },
          { status: 422 },
        ),
    });
    const error = await api
      .post("/api/v1/auth/login", { body: { email: "x", password: "y" } })
      .catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, code: "invalid_input", fields: [{ field: "email" }] });
  });
});

function streamOf(...chunks: string[]): ReadableStream<Uint8Array<ArrayBuffer>> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

describe("event stream", () => {
  it("reads events that are cut anywhere, also inside a Hindi letter", async () => {
    const text = 'event: token\ndata: {"text":"शुल्क"}\n\n: ping\n\nevent: restart\ndata: {}\n\n';
    const bytes = new TextEncoder().encode(text);
    const body = new ReadableStream<Uint8Array<ArrayBuffer>>({
      start(controller) {
        for (let i = 0; i < bytes.length; i += 5) controller.enqueue(bytes.slice(i, i + 5));
        controller.close();
      },
    });
    const events: AssistantEvent[] = [];
    for await (const event of readEvents(body)) events.push(event);
    expect(events).toEqual([
      { event: "token", data: { text: "शुल्क" } },
      { event: "restart", data: {} },
    ]);
  });

  it("ignores events it does not know", async () => {
    expect(parseEvent('event: brand_new\ndata: {"a":1}')).toBeNull();
    const events: AssistantEvent[] = [];
    for await (const event of readEvents(streamOf("event: brand_new\ndata: 1\n\n"))) events.push(event);
    expect(events).toEqual([]);
  });
});
