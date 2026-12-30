import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import type { FreeService, Meter } from "~/files/contract";
import { levelOf, runsOut } from "~/files/services";
import { ServicesPage } from "~/files/services-page";
import { fakeApi, open, problem } from "./helpers";

const JANUARY = { since: "2027-01-01T00:00:00Z", resets: "2027-02-01T00:00:00Z" };
const meter = (
  name: Meter["name"],
  used: number | null,
  limit: number,
  more: Partial<Meter> = {},
): Meter => ({
  name,
  used,
  limit,
  counted_by: used === null ? null : "service",
  ...JANUARY,
  ...more,
});
const day = (date: number) => Date.parse(`2027-01-${String(date).padStart(2, "0")}T00:00:00Z`);

function show(services: FreeService[] | Response) {
  const sent = fakeApi({ "GET /api/v1/services": services });
  open("/services", [{ path: "/services", Component: ServicesPage }]);
  return sent;
}
const panel = async (title: string) =>
  within((await screen.findByRole("heading", { level: 2, name: title })).closest("section") as HTMLElement);

test("a limit is close from four fifths on, and unknown without a number", () => {
  expect([0, 79, 80, 99, 100, 140].map((used) => levelOf(meter("actions", used, 100)))).toEqual([
    "fine",
    "fine",
    "close",
    "close",
    "used_up",
    "used_up",
  ]);
  expect(levelOf(meter("actions", null, 100))).toBeNull();
});

test("a monthly limit says when it runs out, but not in the first days and never for a day or for storage", () => {
  // Half of it in ten days: it lasts until the 21st.
  expect(runsOut(meter("actions", 1000, 2000), day(11))?.toISOString()).toBe("2027-01-21T00:00:00.000Z");
  expect(runsOut(meter("actions", 500, 2000), day(11))).toBeNull();
  expect(runsOut(meter("actions", 1000, 2000), day(3))).toBeNull();
  expect(runsOut(meter("actions", 2000, 2000), day(11))).toBeNull();
  expect(runsOut(meter("actions", null, 2000), day(11))).toBeNull();
  const today = { since: "2027-01-11T00:00:00Z", resets: "2027-01-12T00:00:00Z" };
  expect(runsOut(meter("ai_units", 9000, 10_000, today), day(11) + 3_600_000)).toBeNull();
  expect(runsOut(meter("database", 9e8, 1e9, { since: null, resets: null }), day(11))).toBeNull();
});

test("the operator sees first what is used up, then what is left everywhere", async () => {
  show([
    {
      name: "neon",
      reading: "read",
      meters: [meter("compute", 20, 100), meter("database", 9e7, 1e9, { since: null, resets: null })],
    },
    { name: "github", reading: "read", meters: [meter("actions", 2050, 2000)] },
  ]);
  const attention = within(
    (await screen.findByRole("heading", { name: "This needs your attention" })).closest(
      "section",
    ) as HTMLElement,
  );
  expect(attention.getAllByRole("listitem")).toHaveLength(1);
  expect(attention.getByRole("listitem").textContent).toMatch(
    /GitHub.*used up. Until 1 February.*5:30.*no nightly copies/,
  );
  const neon = await panel("Neon");
  expect(neon.getByText("80 hours left")).toBeTruthy();
  expect(neon.getByText("0.91 GB left")).toBeTruthy();
  expect(neon.getByText(/90 MB of 1 GB used.*only when something is deleted/)).toBeTruthy();
  const github = await panel("GitHub");
  expect(github.getByText("0 minutes left")).toBeTruthy();
  expect(
    github.getByRole("meter", { name: /Minutes for private projects/ }).getAttribute("aria-valuetext"),
  ).toBe("2,050 minutes of 2,000 minutes used.");
});

test("what nobody can read has no bar and no number, but the reason and a way to look", async () => {
  show([
    { name: "render", reading: "not_offered", meters: [meter("server_hours", null, 750)] },
    { name: "github", reading: "refused", meters: [meter("actions", null, 2000)] },
    {
      name: "cloudflare",
      reading: "no_key",
      meters: [meter("ai_units", 350, 10_000, { counted_by: "app" })],
    },
  ]);
  const render = await panel("Render");
  expect(render.getByText("Not readable")).toBeTruthy();
  expect(render.getByText("Free: 750 hours a month")).toBeTruthy();
  expect(render.queryByRole("meter")).toBeNull();
  expect(render.getByRole("link", { name: "Usage at Render" }).getAttribute("href")).toMatch(
    /^https:\/\/dashboard\.render\.com\//,
  );
  expect((await panel("GitHub")).getByText(/does not accept the key any more/)).toBeTruthy();
  const cloudflare = await panel("Cloudflare");
  expect(cloudflare.getByText(/not connected yet/)).toBeTruthy();
  expect(cloudflare.getByText(/Counted by the app itself/)).toBeTruthy();
  expect(screen.getByText("Nothing that the app can read is close to its limit.")).toBeTruthy();
});

test("it reads again only when asked, and says no to everybody else", async () => {
  const sent = show([]);
  await userEvent.click(await screen.findByRole("button", { name: "Read again" }));
  expect(sent).toHaveLength(2);
});

test("somebody who is not the operator reads why there is nothing", async () => {
  show(problem(403, "forbidden", "Only the operator of the app can do this."));
  expect((await screen.findByRole("alert")).textContent).toContain("Only the operator");
});
