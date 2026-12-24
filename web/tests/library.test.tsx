import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import type { Schema } from "~/api/client";
import { LibraryPage } from "~/pages/library";
import { fakeApi, open } from "./helpers";

const AGREEMENT: Schema["LibraryDocument"] = {
  id: "fta-main",
  kind: "agreement",
  name: "Chapters 1 to 20",
  title: "Free Trade Agreement: chapters 1 to 20",
  publisher: "Council of the European Union",
  url: "https://example.org/fta.pdf",
  version: "2026-09-11",
  licence: "Reuse allowed",
  note: "Not in force yet.",
  is_searched: true,
  is_available: true,
  is_pdf: true,
};
const HANDBOOK: Schema["LibraryDocument"] = {
  ...AGREEMENT,
  id: "india-export-procedures",
  kind: "india",
  name: "India's Handbook of Procedures",
  title: "Handbook of Procedures 2023",
  publisher: "Directorate General of Foreign Trade",
  url: "https://example.org/handbook.pdf",
  is_searched: false,
  is_available: false,
};

test("every document opens as our copy or on the official website", async () => {
  fakeApi({ "GET /api/v1/library": [AGREEMENT, HANDBOOK] });
  open("/", [{ path: "/", Component: LibraryPage }]);

  const [agreement, handbook] = await screen.findAllByRole("listitem");
  if (!agreement || !handbook) throw new Error("Two documents were expected");
  const copy = within(agreement).getByRole("link", { name: /^Open the PDF/ });
  expect(copy.getAttribute("href")).toBe("/api/v1/library/fta-main");
  // Its publisher has to agree first, so there is only the way to the official website.
  const links = within(handbook).getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href"))).toEqual(["https://example.org/handbook.pdf"]);
});

test("the search field shortens the list", async () => {
  fakeApi({ "GET /api/v1/library": [AGREEMENT, HANDBOOK] });
  open("/", [{ path: "/", Component: LibraryPage }]);

  await userEvent.type(await screen.findByRole("searchbox", { name: "Find a document" }), "2023 handbook");
  expect(screen.getByRole("status").textContent).toBe("1 of 2 documents");
  expect(screen.queryByText("Chapters 1 to 20")).toBeNull();
});
