import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Schema } from "~/api/client";
import type { FinalAnswer } from "~/api/stream";
import { en } from "~/i18n/en";
import { hi } from "~/i18n/hi";
import { chatReducer, EMPTY_CHAT } from "~/lib/chat";
import { periods, rangeOf, shortDescription } from "~/lib/duty";
import { euro, euroShort, hsCode, percent, share, toNumber } from "~/lib/format";
import { Markdown } from "~/lib/markdown";
import { emptyMaterial, startForm, toRequest } from "~/lib/origin";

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

describe("texts", () => {
  it("translates every text", () => {
    const same: string[] = [];
    const compare = (a: unknown, b: unknown, path: string) => {
      if (typeof a === "string" && a !== "" && a === b) same.push(path);
      if (a && typeof a === "object")
        for (const [key, value] of Object.entries(a))
          compare(value, (b as Record<string, unknown>)[key], `${path}.${key}`);
    };
    compare(en, hi, "");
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

const ANSWER: FinalAnswer = {
  text: "Done [1]",
  conversation_id: "c",
  message_id: "m",
  outcome: "answered",
};

describe("chat", () => {
  it("shows a draft while it is written and keeps only the checked answer", () => {
    const asked = chatReducer(EMPTY_CHAT, { event: "ask", question: "Why?", id: "q" });
    const drafted = chatReducer(asked, { event: "token", data: { text: "Wrong" } });
    expect(drafted).toMatchObject({ step: "plan", draft: "Wrong" });
    const restarted = chatReducer(drafted, { event: "restart", data: {} });
    expect(restarted.draft).toBe("");
    const done = chatReducer(restarted, { event: "answer", data: ANSWER });
    expect(done).toMatchObject({ step: "", draft: "", conversationId: "c" });
    expect(done.messages.map((message) => message.text)).toEqual(["Why?", "Done [1]"]);
    const rated = chatReducer(done, { event: "rate", id: "m", rating: 1 });
    expect(rated.messages[1]).toMatchObject({ rating: 1 });
  });

  it("waits for the user when a document needs approval", () => {
    const content = { number: "NP-1" } as Schema["StatementContent"];
    const state = chatReducer(EMPTY_CHAT, {
      event: "approval",
      data: { conversation_id: "c", kind: "statement", content },
    });
    expect(state).toMatchObject({ step: "", conversationId: "c", approval: { number: "NP-1" } });
    expect(chatReducer(state, { event: "decide" }).approval).toBeNull();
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
