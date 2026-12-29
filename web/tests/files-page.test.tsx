import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { Answer } from "~/files/answer";
import type { FileAnswer, FileSource } from "~/files/contract";
import { FilesPage } from "~/files/page";
import { events, fakeApi, open } from "./helpers";

const SOURCE: FileSource = {
  number: 1,
  file_id: "law",
  file_name: "Law.pdf",
  page: 3,
  heading: "Article 3.22",
  text: "The exporter keeps the records for five years.",
  boxes: [],
  scanned: false,
  url: "",
};
const ANSWER: FileAnswer = {
  id: "a",
  conversation_id: "c",
  question: "How long?",
  text: "Keep them for five years [1].\n\n---\n\n- Scan them today.\n\nWhat do you sell?\n\n> Mangoes\n> Shirts",
  outcome: "answered",
  sources: [SOURCE],
  removed: 0,
  created_at: "2026-12-29T00:00:00Z",
};
const FILES = {
  files: [],
  allowance: { questions_left: 9, questions: 20, bytes_used: 0, bytes: 1, can_open: true },
};

function start(may_read: boolean | null) {
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  Element.prototype.scrollIntoView = () => {};
  const sent = fakeApi({
    "GET /api/v1/files": FILES,
    "GET /api/v1/questions": [],
    "GET /api/v1/choice": { may_read },
    "POST /api/v1/choice": (body: unknown) => ({
      may_read: (body as { may_read?: boolean }).may_read ?? true,
    }),
    "POST /api/v1/questions": (body: unknown) =>
      events(["answer", { ...ANSWER, question: (body as { question: string }).question }]),
  });
  open("/", [{ path: "/", Component: FilesPage }]);
  return sent;
}

test("advice stands apart from the facts, and a tap sends a reply in the same conversation", async () => {
  const user = userEvent.setup();
  const sent = start(false);
  await user.type(await screen.findByLabelText("Your question"), "How long?{Enter}");

  const advice = await screen.findByRole("region", { name: /my advice, not a rule/ });
  expect(within(advice).getByText("What do you sell?")).toBeTruthy();
  expect(within(advice).queryByText(/five years/)).toBeNull();
  expect(screen.queryByText(/---|> Mangoes/)).toBeNull();

  await user.click(within(advice).getByRole("button", { name: "Mangoes" }));
  await waitFor(() => expect(screen.getAllByRole("region", { name: /advice/ })).toHaveLength(2));
  const asked = sent.filter(({ url, method }) => method === "POST" && url.endsWith("/questions"));
  expect(asked[1]?.body).toMatchObject({ question: "Mangoes", conversation_id: "c" });
  // Only the newest answer has replies.
  expect(screen.getAllByRole("button", { name: "Mangoes" })).toHaveLength(1);
});

const OFFICIAL = { ...SOURCE, number: 2, file_id: "eu", file_name: "EU law", url: "https://example.com/law" };
test.each([
  ["own", [SOURCE], "Pages behind this answer (1) · from your own files, not checked by us", 1],
  ["mixed", [SOURCE, OFFICIAL], "Pages behind this answer (2) · 1 from your own files, not checked by us", 1],
  ["official", [OFFICIAL], "Pages behind this answer (1)", 0],
])("says beside an answer with %s sources what nobody checked", async (_, sources, summary, labels) => {
  fakeApi({ "GET /api/v1/files": FILES });
  open("/", [{ path: "/", element: <Answer answer={{ ...ANSWER, sources }} onShow={() => {}} /> }]);
  await screen.findByRole("article");
  expect(document.querySelector(".sources > summary")?.textContent).toBe(summary);
  expect(screen.queryAllByText("Your own file, not checked by us")).toHaveLength(labels);
});

test("says once that chats may be read, and can be switched off", async () => {
  const user = userEvent.setup();
  const sent = start(null);
  const choices = () => sent.filter(({ url, method }) => method === "POST" && url.endsWith("/choice"));
  const find = () => screen.queryByRole("region", { name: /We may read your chats/ });
  await waitFor(() => expect(find()).toBeTruthy());
  // The server knows that the person has seen it, and the notice stays until somebody closes it.
  await waitFor(() => expect(choices().map(({ body }) => body)).toEqual([{ has_seen: true }]));
  expect(await screen.findByText(/We may read chats that use no PDF/)).toBeTruthy();
  await user.click(within(find() as HTMLElement).getByRole("button", { name: "Switch it off" }));
  await waitFor(() => expect(find()).toBeNull());
  expect(choices().at(-1)?.body).toEqual({ may_read: false });
  expect(screen.queryByText(/We may read chats that use no PDF/)).toBeNull();
});

test.each([true, false])("does not repeat the notice (%s)", async (may_read) => {
  const sent = start(may_read);
  await screen.findByLabelText("Your question");
  await waitFor(() => expect(sent.some(({ url }) => url.endsWith("/choice"))).toBe(true));
  expect(screen.queryByRole("region", { name: /We may read your chats/ })).toBeNull();
  expect(sent.filter(({ method, url }) => method === "POST" && url.endsWith("/choice"))).toEqual([]);
});
