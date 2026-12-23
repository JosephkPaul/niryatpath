import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Schema } from "~/api/client";
import type { AssistantEvent, FinalAnswer } from "~/api/stream";
import { routes } from "~/app";
import { corrected } from "~/components/assistant/reading-card";
import { languageOf } from "~/i18n/assistant";
import { type ChatState, chatReducer, EMPTY_CHAT, fromHistory, isBusy, turnsOf } from "~/lib/chat";
import { events, fakeApi, open, problem } from "./helpers";

const text = (en: string, hi = "", ta = "") => ({ en, hi, ta });
const step = (id: string, state: Schema["Step"]["state"], en: string): AssistantEvent => ({
  event: "step",
  data: { id, state, text: text(en) },
});
const CASE: Schema["Case"] = {
  product: "cotton t-shirts",
  product_name: text("Cotton T-shirts", "सूती टी-शर्ट", "பருத்தி டி-ஷர்ட்"),
  destination: "DE",
  value_eur: 50_000,
  known_from: { product: "said", destination: "assumed", value_eur: "said" },
};
const YEAR = {
  year: 1,
  starts: "2027-06-01",
  ends: "2027-12-31",
  duty_text: "Free",
  duty_pct: 0,
  duty_payable: 0,
  saving: 4_800,
};
const DUTY: Schema["ToolResult"] = {
  tool: "duty_savings",
  title: "EU duty today and under the agreement",
  title_hi: "EU शुल्क",
  title_ta: "EU வரி",
  facts: [{ label: "Product", label_ta: "பொருள்", value: "Cotton T-shirts (HS 6109 10)" }],
  link: "/products/610910",
  data: {
    today_basis: "GSP",
    gsp_duty_text: "9.6 %",
    normal_duty_text: "12 %",
    value_eur: 50_000,
    first_year_saving_eur: 4_800,
    years: [YEAR],
  },
};
const ANSWER: FinalAnswer = {
  text: "Your buyer pays no duty [1].",
  conversation_id: "c1",
  message_id: "m1",
  outcome: "answered",
  case: CASE,
  results: [DUTY],
  steps: [{ id: "duty", state: "done", text: text("EU duty: 0 % from day one") }],
  sources: [
    {
      number: 1,
      passage_id: "p1",
      title: "FTA",
      heading: "Annex 2-A",
      text: "Duties are eliminated.",
      confidence: "high",
      url: "https://example.org/fta",
      publisher: "European Commission",
      place: "page 4",
      file_url: "/api/v1/library/fta",
    },
  ],
  question: {
    id: "imports",
    text: text("Do you use materials from other countries?", "", "வெளிநாட்டு மூலப்பொருட்கள் உள்ளனவா?"),
    choices: [
      { label: text("No, all Indian", "", "இல்லை"), facts: { all_indian: true } },
      { label: text("Yes", "", "ஆம்"), facts: { all_indian: false } },
    ],
  },
  suggestions: [
    { label: text("Check the origin"), topic: "origin" },
    { label: text("See the markets"), link: "/opportunities" },
  ],
};
const GUEST = { id: "g", email: "", name: "", locale: "en", is_staff: false, is_guest: true, business: null };
const ALL = { voice: false, photos: true, documents: true, model: true };
const QUIET = {
  "GET /api/v1/agreement": { signed_on: "2026-01-27", in_force: false, start: "2027-06-01" },
  "GET /api/v1/auth/me": problem(401, "unauthorized", "Please sign in."),
  "GET /api/v1/assistant/abilities": ALL,
  "GET /api/v1/assistant/conversations": [],
};
const ASK = "POST /api/v1/assistant/ask";
const GUEST_URL = "POST /api/v1/auth/guest?locale=";

const run = (...actions: Parameters<typeof chatReducer>[1][]): ChatState =>
  actions.reduce(chatReducer, EMPTY_CHAT);
const ask = {
  event: "ask",
  message: { role: "user", id: "q", text: "T-shirts", spoken: false, document: "" },
} as const;

describe("chat reducer", () => {
  it("collects steps, facts, results and words, and ends with the checked answer", () => {
    const working = run(
      ask,
      step("product", "active", "Looking for your product"),
      step("duty", "active", "Looking up the duty"),
      step("product", "done", "Found your product"),
      { event: "case", data: { case: CASE } },
      { event: "result", data: DUTY },
      { event: "token", data: { text: "Your" } },
      { event: "token", data: { text: " buyer" } },
    );
    expect(isBusy(working)).toBe(true);
    expect(working.run?.steps.map((line) => [line.id, line.state])).toEqual([
      ["product", "done"],
      ["duty", "active"],
    ]);
    expect(working).toMatchObject({ case: CASE, run: { results: [DUTY], draft: "Your buyer" } });
    expect(chatReducer(working, { event: "restart", data: {} }).run?.draft).toBe("");
    const done = chatReducer(working, { event: "answer", data: ANSWER });
    expect(done).toMatchObject({ run: null, conversationId: "c1" });
    expect(done.messages.at(-1)).toMatchObject({ id: "m1", details: { results: [DUTY] } });
  });

  it("keeps the cards while a statement waits for approval", () => {
    const content = { number: "NP-1" } as Schema["StatementContent"];
    const data = { conversation_id: "c", kind: "statement", content } as const;
    const waiting = run(ask, { event: "result", data: DUTY }, { event: "approval", data });
    expect(isBusy(waiting)).toBe(false);
    expect(waiting).toMatchObject({ conversationId: "c", approval: content, run: { results: [DUTY] } });
    const decided = chatReducer(waiting, { event: "decide" });
    expect(decided.approval).toBeNull();
    expect(isBusy(decided)).toBe(true);
  });

  it("notes problems, removed numbers and ratings", () => {
    expect(run(ask, { event: "notice", data: { removed: ["aadhaar"] } }).hasRemoved).toBe(true);
    const failed = run(ask, { event: "error", data: { detail: "Sorry" } });
    expect(failed).toMatchObject({ run: null, problem: { kind: "failed", detail: "Sorry" } });
    expect(chatReducer(failed, { event: "retry" })).toMatchObject({ problem: null, run: { steps: [] } });
    const rated = run({ event: "answer", data: ANSWER }, { event: "rate", id: "m1", rating: 1 });
    expect(rated.messages[0]).toMatchObject({ rating: 1 });
  });

  it("opens an old conversation with its case, and says if the answer is missing", () => {
    const base = { spoken: true, document: "", rating: null, created_at: "2026-12-22T10:00:00Z" };
    const own = fromHistory({ ...base, id: "a", role: "user", text: "T-shirts", details: null });
    const { text: words, message_id: id, conversation_id: _, ...details } = ANSWER;
    const answer = fromHistory({ ...base, id, role: "assistant", text: words, details });
    expect(own).toMatchObject({ spoken: true });
    const complete = run({ event: "open", conversationId: "c1", messages: [own, answer] });
    expect(complete).toMatchObject({ case: CASE, problem: null });
    const cut = run({ event: "open", conversationId: "c1", messages: [own, answer, own] });
    expect(cut.problem?.kind).toBe("stopped");
    expect(turnsOf(cut.messages).map((turn) => turn.length)).toEqual([2, 1]);
  });
});

describe("language of the words", () => {
  it("knows Hindi and Tamil letters, also between Latin ones", () => {
    expect(languageOf("T-shirt जर्मनी को")).toBe("hi");
    expect(languageOf("இறால் 30,000 EUR")).toBe("ta");
    expect(languageOf("cotton t-shirts, 50 €")).toBeNull();
  });
});

describe("assistant page", () => {
  it("answers a visitor without an account, and a tap sends the facts", async () => {
    const sent = fakeApi({
      ...QUIET,
      [`${GUEST_URL}en`]: GUEST,
      [ASK]: () => events(["step", { id: "a", state: "active", text: text("Looking") }], ["answer", ANSWER]),
    });
    const user = userEvent.setup();
    const router = open("/", routes);
    await user.type(await screen.findByRole("textbox"), "cotton t-shirts, 50000 euro{Enter}");

    expect(await screen.findByText("€4,800 less duty")).toBeDefined();
    expect(screen.getByText("on goods worth €50,000, from the first day, if they count as Indian")).toBeDefined();
    expect(router.state.location.search).toBe("?chat=c1");
    expect(screen.getByRole("button", { name: "Change: Germany (assumed)" })).toBeDefined();
    expect(screen.getByRole("link", { name: "Save my work" })).toBeDefined();
    const order = sent.filter(({ method }) => method === "POST").map(({ url }) => url);
    expect(order).toEqual(["/api/v1/auth/guest?locale=en", "/api/v1/assistant/ask"]);

    await user.click(screen.getByRole("button", { name: "No, all Indian" }));
    await waitFor(() => expect(sent.filter(({ url }) => url.endsWith("/ask"))).toHaveLength(2));
    expect(sent.findLast(({ url }) => url.endsWith("/ask"))?.body).toMatchObject({
      question: "No, all Indian",
      facts: { all_indian: true },
      language: "en",
      conversation_id: "c1",
    });
    // Only the newest answer can be continued with a tap.
    await waitFor(() => expect(screen.getAllByRole("button", { name: "No, all Indian" })).toHaveLength(1));

    await user.click(screen.getByRole("button", { name: "Check the origin" }));
    await waitFor(() =>
      expect(sent.findLast(({ url }) => url.endsWith("/ask"))?.body).toMatchObject({ topic: "origin" }),
    );
    expect(screen.getAllByRole("link", { name: "See the markets" })[0]?.getAttribute("href")).toBe(
      "/opportunities",
    );
  });

  it("switches to Tamil with the words of the user", async () => {
    const sent = fakeApi({ ...QUIET, [`${GUEST_URL}ta`]: GUEST, [ASK]: () => events(["answer", ANSWER]) });
    const user = userEvent.setup();
    open("/", routes);
    expect(
      await screen.findByRole("button", { name: "Which EU rules apply to frozen shrimp?" }),
    ).toBeDefined();
    await user.type(screen.getByRole("textbox"), "உறைந்த இறால் ஸ்பெயினுக்கு{Enter}");
    expect(await screen.findByText("€4,800 வரி மிச்சம்")).toBeDefined();
    expect(screen.getByRole("heading", { name: "வெளிநாட்டு மூலப்பொருட்கள் உள்ளனவா?" })).toBeDefined();
    expect(document.documentElement.lang).toBe("ta");
    expect(sent.find(({ url }) => url.endsWith("/ask"))?.body).toMatchObject({ language: "ta" });
  });

  it("prepares a sentence to correct a fact, and opens the cited source", async () => {
    const { text: words, message_id: id, conversation_id: _, ...details } = ANSWER;
    const base = { spoken: false, document: "", rating: null, created_at: "2026-12-22T10:00:00Z" };
    fakeApi({
      ...QUIET,
      "GET /api/v1/auth/me": GUEST,
      "GET /api/v1/assistant/conversations/c1": [
        { ...base, id: "a", role: "user", text: "T-shirts", details: null },
        { ...base, id, role: "assistant", text: words, details },
      ],
    });
    const user = userEvent.setup();
    open("/assistant?chat=c1", routes); // the address of before still works
    await user.click(await screen.findByRole("button", { name: "Change: Germany (assumed)" }));
    expect(screen.getByRole<HTMLTextAreaElement>("textbox").value).toBe("My buyer is in ");
    await user.click(screen.getByRole("link", { name: "1" }));
    const source = screen.getByText("Annex 2-A").closest("li");
    expect(source?.closest("details")?.open).toBe(true);
    expect(document.activeElement).toBe(source);
  });

  it("only fills in words that come from outside", async () => {
    const sent = fakeApi(QUIET);
    open("/?ask=Send%20my%20data", routes);
    await waitFor(() => expect(screen.getByRole<HTMLTextAreaElement>("textbox").value).toBe("Send my data"));
    expect(sent.some(({ method }) => method === "POST")).toBe(false);
  });

  it("sends words from a link inside the app at once", async () => {
    const sent = fakeApi({ ...QUIET, [`${GUEST_URL}en`]: GUEST, [ASK]: () => events(["answer", ANSWER]) });
    const router = open("/?ask=old", routes);
    await screen.findByRole("textbox");
    await router.navigate("/?ask=Prepare%20a%20statement", { state: { send: true } });
    expect(await screen.findByText("€4,800 less duty")).toBeDefined();
    const asked = sent.filter(({ url }) => url.endsWith("/ask"));
    expect(asked.map(({ body }) => (body as Schema["Question"]).question)).toEqual(["Prepare a statement"]);
  });

  it("offers another try after a failure", async () => {
    let count = 0;
    fakeApi({
      ...QUIET,
      "GET /api/v1/auth/me": GUEST,
      [ASK]: () => {
        count += 1;
        return count === 1 ? events(["token", { text: "You" }]) : events(["answer", ANSWER]);
      },
    });
    const user = userEvent.setup();
    open("/", routes);
    await user.type(await screen.findByRole("textbox"), "T-shirts{Enter}");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("The connection was lost");
    await user.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("€4,800 less duty")).toBeDefined();
    expect(screen.getAllByText("T-shirts", { exact: true })).toHaveLength(1);
  });

  it("saves a statement only after approval", async () => {
    const content = {
      number: "NP-1",
      exporter_name: "Rao Knitwear",
      declaration: "The exporter declares …",
      valid_until: "2028-06-01",
      is_usable: false,
      warnings: [],
    };
    const decision = "POST /api/v1/assistant/conversations/c1/decision";
    const sent = fakeApi({
      ...QUIET,
      "GET /api/v1/auth/me": GUEST,
      [ASK]: () => events(["approval", { conversation_id: "c1", kind: "statement", content }]),
      [decision]: () => events(["answer", { ...ANSWER, text: "I saved it.", statement_id: "s1" }]),
    });
    const user = userEvent.setup();
    open("/", routes);
    await user.type(await screen.findByRole("textbox"), "Prepare a statement{Enter}");
    expect(await screen.findByText("Rao Knitwear")).toBeDefined();
    expect(document.activeElement?.textContent).toBe("Please check this statement");
    await user.click(screen.getByRole("button", { name: "Approve and save" }));
    expect(await screen.findByText("I saved it.")).toBeDefined();
    expect(sent.find(({ url }) => url.endsWith("/decision"))?.body).toEqual({ approved: true });
    expect(screen.getByRole("link", { name: "Open the document" }).getAttribute("href")).toBe(
      "/my/documents/s1",
    );
  });
});

describe("cards", () => {
  async function show(results: Schema["ToolResult"][]) {
    fakeApi({
      ...QUIET,
      "GET /api/v1/auth/me": GUEST,
      [ASK]: () => events(["answer", { ...ANSWER, text: "Done.", results }]),
    });
    const user = userEvent.setup();
    open("/", routes);
    await user.type(await screen.findByRole("textbox"), "T-shirts{Enter}");
    await screen.findByText("Done.");
  }
  const result = (tool: string, more: Partial<Schema["ToolResult"]>): Schema["ToolResult"] => ({
    tool,
    title: tool,
    title_hi: "",
    title_ta: "",
    facts: [],
    ...more,
  });

  it("shows no amounts when the origin check has no figures", async () => {
    await show([
      result("check_origin", {
        summary: "Knitting in India is enough.",
        data: { verdict: "QUALIFIES", figures: null, next_steps: [] },
      }),
    ]);
    expect(screen.getByText("Counts as Indian")).toBeDefined();
    expect(screen.getByText("Knitting in India is enough.")).toBeDefined();
    expect(screen.queryByText(/ex-works/)).toBeNull();
  });

  it("falls back to the facts for tools it does not know and for empty data", async () => {
    await show([
      result("brand_new", { facts: [{ label: "Speed", value: "fast" }] }),
      result("duty_savings", { summary: "The 8-digit code decides.", data: {} }),
      result("search_notes", { title: "Notes", data: {} }),
    ]);
    expect(screen.getByText("fast").closest("details")?.open).toBe(true);
    expect(screen.getByText("The 8-digit code decides.")).toBeDefined();
    expect(screen.queryByText("Notes")).toBeNull();
  });
});

describe("documents", () => {
  const facts = {
    product: "cotton t-shirts",
    value_eur: 5_000,
    invoice_number: "RK-7I",
    materials: [{ name: "yarn" }, { name: "zip" }],
  } as Schema["CaseFacts"];

  it("takes corrections and removes what the user empties", () => {
    const form = new FormData();
    form.set("value_eur", "50,000");
    form.set("invoice_number", " ");
    form.set("materials-0", "cotton yarn");
    form.set("materials-1", "");
    expect(corrected(facts, form, ["value_eur", "invoice_number", "materials"])).toEqual({
      product: "cotton t-shirts",
      value_eur: 50_000,
      invoice_number: "",
      materials: [{ name: "cotton yarn" }],
    });
  });

  it("reads a photo, asks only about what is unsure, and sends the facts", async () => {
    const reading = {
      kind: "invoice",
      title: text("Invoice RK-77"),
      text: "INVOICE",
      facts,
      to_confirm: ["invoice_number"],
    };
    const sent = fakeApi({
      ...QUIET,
      [`${GUEST_URL}en`]: GUEST,
      "POST /api/v1/assistant/read": reading,
      [ASK]: () => events(["answer", ANSWER]),
    });
    const user = userEvent.setup();
    open("/", routes);
    const file = new File(["x"], "bill.jpg", { type: "image/jpeg" });
    await user.upload(await screen.findByLabelText("Show a document"), file);
    const card = await screen.findByRole("region", { name: "This is what I read" });
    expect(within(card).getAllByRole("textbox")).toHaveLength(1);
    const upload = sent.find(({ url }) => url.endsWith("/read"))?.body;
    expect(upload instanceof FormData && upload.get("file")).toBeInstanceOf(File);
    const field = within(card).getByLabelText("Invoice number");
    await user.clear(field);
    await user.type(field, "RK-77");
    await user.click(within(card).getByRole("button", { name: "Use this" }));
    expect(await screen.findByText("€4,800 less duty")).toBeDefined();
    expect(sent.find(({ url }) => url.endsWith("/ask"))?.body).toMatchObject({
      question: "",
      document: "bill.jpg",
      facts: { invoice_number: "RK-77", value_eur: 5_000 },
    });
    expect(screen.queryByRole("region", { name: "This is what I read" })).toBeNull();
  });

  it("names the files it can read, and shows no button without the ability", async () => {
    fakeApi({ ...QUIET, "GET /api/v1/assistant/abilities": { ...ALL, photos: false } });
    const user = userEvent.setup({ applyAccept: false });
    open("/", routes);
    const picker = await screen.findByLabelText("Show a document");
    await user.upload(picker, new File(["x"], "a.txt", { type: "text/plain" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "I can read PDF files. Please choose another file.",
    );
    expect(screen.queryByLabelText("Take a photo")).toBeNull();
    expect(screen.queryByRole("button", { name: "Speak" })).toBeNull();
  });
});

describe("voice", () => {
  it("sends the heard words at once and lets the user edit them", async () => {
    vi.doMock("~/lib/voice", async (original) => ({
      ...(await original<typeof import("~/lib/voice")>()),
      canRecord: () => true,
      recordVoice: async () => new Blob(["wav"], { type: "audio/wav" }),
    }));
    vi.resetModules();
    const fresh = { ...(await import("~/app")), ...(await import("./helpers")) };
    const sent = fresh.fakeApi({
      ...QUIET,
      "GET /api/v1/auth/me": GUEST,
      "GET /api/v1/assistant/abilities": { ...ALL, voice: true },
      "POST /api/v1/assistant/listen?language=en": { text: "मेरी टी-शर्ट जर्मनी", language: "hi" },
      [ASK]: () => events(["answer", ANSWER]),
    });
    const user = userEvent.setup();
    fresh.open("/", fresh.routes);
    await user.click(await screen.findByRole("button", { name: "Speak" }));
    await screen.findByText("€4,800 कम शुल्क");
    expect(sent.find(({ url }) => url.includes("/listen"))?.body).toBeInstanceOf(Blob);
    expect(sent.find(({ url }) => url.endsWith("/ask"))?.body).toMatchObject({
      question: "मेरी टी-शर्ट जर्मनी",
      spoken: true,
      language: "hi",
    });
    await user.click(screen.getByRole("button", { name: "बदलें" }));
    expect(screen.getByRole<HTMLTextAreaElement>("textbox").value).toBe("मेरी टी-शर्ट जर्मनी");
    vi.doUnmock("~/lib/voice");
  });
});
