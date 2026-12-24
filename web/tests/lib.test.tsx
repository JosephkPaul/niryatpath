import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Schema } from "~/api/client";
import { ASSISTANT_TEXTS } from "~/i18n/assistant";
import { en } from "~/i18n/en";
import { hi } from "~/i18n/hi";
import { periods, rangeOf, shortDescription } from "~/lib/duty";
import { euro, euroShort, hsCode, percent, share, toNumber } from "~/lib/format";
import { Markdown } from "~/lib/markdown";
import { emptyMaterial, startForm, toRequest } from "~/lib/origin";
import { ToolsPage } from "~/pages/tools";
import { fakeApi, open } from "./helpers";

describe("format", () => {
  it("writes numbers the way people read them", () => {
    expect(euro(4800, "en")).toBe("€4,800");
    expect(euroShort(67_345_000, "en")).toBe("€67.3 million");
    expect(euroShort(67_345_000, "hi")).toContain("करोड़");
    expect(euroShort(960, "en")).toBe("€960");
    expect([percent(9.6), percent(12), share(0.1002)]).toEqual(["9.6 %", "12 %", "10.0 %"]);
    expect([hsCode("610910"), hsCode("61091000")]).toEqual(["6109 10", "6109 10 00"]);
  });

  it("reads numbers the way people type them", () => {
    expect([toNumber("1,200.50"), toNumber(" 7 "), toNumber(""), toNumber("ten")]).toEqual([
      1200.5,
      7,
      undefined,
      undefined,
    ]);
  });
});

describe("tools page", () => {
  it("shows the news that the staff has published", async () => {
    const item = {
      title: "Council adopts the decision",
      url: "https://example.eu/news",
      source: "European Council",
      published_on: "2026-12-16",
      comment: "Nothing changes for you yet.",
    };
    fakeApi({ "GET /api/v1/agreement": { in_force: false, start: "2027-06-01", news: [item] } });
    open("/tools", [{ path: "/tools", Component: ToolsPage }]);
    expect((await screen.findByRole("link", { name: item.title })).getAttribute("href")).toBe(item.url);
    screen.getByRole("heading", { name: "Official news" });
    screen.getByText(item.comment);
  });
});

describe("texts", () => {
  it("translates every text", () => {
    const same: string[] = [];
    const compare = (a: unknown, b: unknown, path: string) => {
      if (typeof a === "string" && a !== "" && a === b) same.push(path);
      if (a && typeof a === "object")
        for (const [key, value] of Object.entries(a))
          compare(value, (b as Record<string, unknown>)[key], `${path}.${key}`);
    };
    compare(en, hi, "hi");
    // The conversation page has its own texts.
    compare(ASSISTANT_TEXTS.en, ASSISTANT_TEXTS.hi, "assistant.hi");
    compare(ASSISTANT_TEXTS.en, ASSISTANT_TEXTS.ta, "assistant.ta");
    expect(same).toEqual([]);
  });
});

function year(n: number, rate: number): Schema["YearRow"] {
  const starts = n === 1 ? "2027-06-01" : `${2026 + n}-01-01`;
  const [duty_payable, saving] = [rate * 100, 2000 - rate * 100];
  return {
    year: n,
    starts,
    ends: `${2026 + n}-12-31`,
    duty_text: `${rate} %`,
    duty_pct: rate,
    duty_payable,
    saving,
  };
}

describe("duty", () => {
  it("joins years with the same duty", () => {
    const rows = periods([year(1, 7), year(2, 7), year(3, 6.7), year(4, 0), year(5, 0)]);
    expect(rows.map((row) => [row.label, row.duty])).toEqual([
      ["2027–2028", 700],
      ["2029", 670],
      ["2030 →", 0],
    ]);
  });

  it("summarises several tariff lines", () => {
    expect(rangeOf([4.2, null, 12])).toEqual({ min: 4.2, max: 12 });
    expect(rangeOf([null])).toBeNull();
    expect(shortDescription("Crustaceans > Frozen > Other shrimps > Deepwater rose shrimps")).toBe(
      "Other shrimps › Deepwater rose shrimps",
    );
  });
});

describe("origin form", () => {
  const rules = { hs_code: "610910", rules: [{ id: "r1" }] } as Schema["OriginRulesResponse"];

  it("turns typed texts into a request", () => {
    const form = startForm(rules, null);
    form.materials = [{ ...emptyMaterial([]), hsCode: "5205 24", value: "2.10" }];
    form.exWorks = "5";
    expect(toRequest(form, "Material")).toMatchObject({
      hs_code: "610910",
      rule_id: "r1",
      ex_works_price: 5,
      fob_price: null,
      materials: [{ name: "Material 1", hs_code: "520524", value: 2.1, proof_of_origin: false }],
    });
  });
});

describe("markdown", () => {
  it("shows text, lists, bold and references, but never HTML", () => {
    const { container } = render(
      <Markdown
        text={"**Yes.** See [1].\n\n- one\n- <img src=x onerror=alert(1)>"}
        reference={(number) => <a href={`#s${number}`}>{number}</a>}
      />,
    );
    expect(screen.getByText("Yes.").tagName).toBe("STRONG");
    expect(screen.getByRole("link", { name: "1" }).getAttribute("href")).toBe("#s1");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(container.querySelector("img")).toBeNull();
  });
});
