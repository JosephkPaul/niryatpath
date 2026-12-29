import { describe, expect, it } from "vitest";
import { parseAnswerEvent } from "~/files/api";
import { type FileAnswer, LIMITS } from "~/files/contract";
import { cut, type Line, type PageText } from "~/files/cut";
import { linesOf, needsScan, type Piece } from "~/files/lines";
import { EMPTY, type FileChatAction, fileChatReducer, visibleDraft } from "~/files/use-file-chat";

const TITLES = ["", "Scope", "Time", "Errors", "Records", "Audits"];
const SENTENCE = "The customs authority of the importing Party shall not reject a claim without a reason.";

/** Lines of one page below each other. An empty text leaves room, as between two paragraphs. */
function page(number: number, texts: string[], { top = 0.12, size = 0.012, scanned = false } = {}): PageText {
  const lines = texts.flatMap((text, index): Line[] =>
    text === "" ? [] : [{ text, box: [0.1, top + index * 0.02, 0.8, 0.015], size }],
  );
  return { page: number, lines, scanned };
}

const headings = (pages: PageText[]) => cut(pages).map((passage) => [passage.page, passage.heading]);

describe("cutting a PDF into passages", () => {
  it("knows the article, its title and the page", () => {
    const pages = [
      page(1, [
        "ARTICLE 3.17",
        "",
        "Time of the claim",
        "",
        `1. ${SENTENCE}`,
        "",
        "Article 3.18",
        "",
        "Statement on origin",
        "",
        SENTENCE,
      ]),
      page(2, [`2. ${SENTENCE}`]),
    ];
    expect(headings(pages)).toEqual([
      [1, "ARTICLE 3.17 Time of the claim"],
      [1, "Article 3.18 Statement on origin"],
      [2, "Article 3.18 Statement on origin"],
    ]);
  });

  it("knows a title that stands close to the text below it, and takes no formula for a heading", () => {
    const at = (text: string, top: number, size = 0.0143): Line => ({
      text,
      box: [0.2, top, 0.4, 0.0178],
      size,
    });
    const lines = [
      at("Article 3.8", 0.481),
      at("Cumulation", 0.497),
      at("Each Party shall provide that a good of the other Party counts as its own.", 0.527),
      at("QVC=", 0.6, 0.0166),
      at("value of the good", 0.63),
    ];
    expect(headings([{ page: 8, lines, scanned: false }])).toEqual([[8, "Article 3.8 Cumulation"]]);
  });

  it("keeps the number of an article that begins at the top of a page", () => {
    const pages = [1, 2, 3, 4, 5].map((number) =>
      // The last line has no full stop, as in a table.
      page(
        number,
        ["EU/IN/Agreement", `ARTICLE 3.${number}`, "", TITLES[number] ?? "", "", SENTENCE, "", "Total 5"],
        {
          top: 0.03,
        },
      ),
    );
    expect(headings(pages)).toEqual(
      [1, 2, 3, 4, 5].map((number) => [number, `ARTICLE 3.${number} ${TITLES[number]}`]),
    );
    expect(cut(pages)[1]?.text).toBe(`${SENTENCE} Total 5`);
  });

  it("leaves out headers, footers, page numbers and tables of contents", () => {
    const body = [1, 2, 3, 4].map((number) => {
      const { lines, ...rest } = page(
        number,
        ["CHAPTER 2 - page 1", "", "", "", "", `${SENTENCE} (${number})`],
        { top: 0.03 },
      );
      const footer: Line = { text: `- ${number} -`, box: [0.4, 0.95, 0.1, 0.015], size: 0.012 };
      return { ...rest, lines: [...lines, footer] };
    });
    const contents = page(5, [
      "Article 1 ............ 3",
      "Article 2 ............ 4",
      "Article 3 ............ 9",
    ]);
    expect(cut([...body, contents]).map(({ text }) => text)).toEqual(
      [1, 2, 3, 4].map((n) => `${SENTENCE} (${n})`),
    );
  });

  it("does not take a sentence for a heading", () => {
    const pages = [
      page(1, [
        "Article 1 Scope",
        "",
        SENTENCE,
        "",
        "Article 3(2) and Annex II apply to toys.",
        "",
        "Article 4 applies too.",
      ]),
    ];
    expect(headings(pages)).toEqual([[1, "Article 1 Scope"]]);
  });

  it("makes passages that fit, cuts them between paragraphs, and marks their place", () => {
    const paragraph = [SENTENCE, SENTENCE, SENTENCE, SENTENCE, ""];
    const passages = cut([page(1, Array.from({ length: 8 }, () => paragraph).flat())]);
    expect(passages.length).toBeGreaterThan(1);
    for (const { text, boxes } of passages) {
      expect(text.length).toBeLessThanOrEqual(LIMITS.passageLength);
      expect(text).toMatch(/^The customs .* reason\.$/);
      expect(boxes).toHaveLength(1);
    }
    expect(passages[0]?.boxes[0]?.[1]).toBe(0.12);
  });

  it("joins a word that was divided at the end of a line, and keeps a real hyphen", () => {
    const pages = [page(1, ["The infor-", "mation about trade-", "related rules. The information is free."])];
    expect(cut(pages)[0]?.text).toBe("The information about trade-related rules. The information is free.");
  });

  it("keeps a line that is mostly inside the pages, although a table brought it to the edge of some", () => {
    const row = "Leather shoes | 6403 | free";
    const pages = Array.from({ length: 12 }, (_, index) =>
      page(index + 1, [row, "", "", "", "", "", "", SENTENCE], { top: index < 5 ? 0.02 : 0.3 }),
    );
    const all = cut(pages)
      .map(({ text }) => text)
      .join(" ");
    expect(all.match(/Leather shoes/g)).toHaveLength(12);
    // The same line only at the edge is a header.
    expect(cut(pages.slice(0, 5))[0]?.text).toBe(SENTENCE);
  });

  it("leaves out a table of contents with Roman page numbers or a column of them", () => {
    const contents = ["Scope ........ iv", "Time ........ | 12", "Errors ........ 14"];
    expect(cut([page(1, contents)])).toEqual([]);
  });

  it("does not take every line of a page in larger letters for a heading", () => {
    const small = Array.from({ length: 6 }, (_, index) =>
      page(index + 2, [SENTENCE, SENTENCE], { size: 0.009 }),
    );
    const pages = [
      page(1, ["Article 1 Scope", "", "The Parties trade", "", "goods of all kinds."]),
      ...small,
    ];
    expect(headings(pages)[0]).toEqual([1, "Article 1 Scope"]);
    expect(cut(pages)[0]?.text).toContain("The Parties trade goods of all kinds.");
  });

  it("remembers which text was read from a picture", () => {
    expect(cut([page(1, [SENTENCE], { scanned: true })])[0]?.scanned).toBe(true);
  });
});

describe("lines of a page", () => {
  const paper = { width: 600, height: 800, transform: [1, 0, 0, -1, 0, 800] };
  const piece = (str: string, x: number, y: number, width = str.length * 5): Piece => ({
    str,
    transform: [10, 0, 0, 10, x, y],
    width,
  });

  it("puts pieces together, and keeps the cells of a table apart", () => {
    const pieces = [
      piece("Duty", 60, 700),
      piece("free", 83, 700),
      piece("5", 60, 680),
      piece("12%", 200, 680),
    ];
    expect(linesOf(pieces, paper).map(({ text }) => text)).toEqual(["Duty free", "5 | 12%"]);
  });

  it("shows the raised number of a footnote as such, so that nobody reads 5 years as 54", () => {
    const raised: Piece = { str: "4", transform: [6, 0, 0, 6, 65, 704], width: 3 };
    const [line] = linesOf([piece("5", 60, 700), raised, piece("years", 72, 700)], paper);
    expect(line?.text).toBe("5⁴ years");
  });

  it("knows the place as parts of the page", () => {
    const [line] = linesOf([piece("Words", 60, 700, 300)], paper);
    expect(line?.box.map((part) => Math.round(part * 1000) / 1000)).toEqual([0.1, 0.113, 0.5, 0.016]);
  });

  it("leaves out text that is turned, such as a stamp at the side", () => {
    expect(linesOf([{ str: "COPY", transform: [0, 10, -10, 0, 20, 400], width: 20 }], paper)).toEqual([]);
  });

  it.each([
    ["an empty page", "", true],
    ["a page with letters that nobody can read", "\uE001\uE002\uE003".repeat(20), true],
    ["a normal page", SENTENCE, false],
  ])("reads %s as a picture: %#", (_, text, expected) => {
    expect(needsScan(text ? [{ text, box: [0, 0, 1, 1], size: 0.01 }] : [])).toBe(expected);
  });
});

describe("the conversation", () => {
  const answer: FileAnswer = {
    id: "1",
    conversation_id: "c",
    question: "Why?",
    text: "Because [1].",
    outcome: "answered",
    sources: [],
    removed: 0,
    created_at: "",
  };
  const state = (...actions: FileChatAction[]) => actions.reduce(fileChatReducer, EMPTY);

  it("shows the words as they come, and then the checked answer", () => {
    const asked: FileChatAction = { event: "ask", key: "k", question: "Why?" };
    const words: FileChatAction[] = ["Bec", "ause"].map((data) => ({ event: "words", data }));
    expect(state(asked, ...words).running?.draft).toBe("Because");
    const done = state(asked, ...words, { event: "answer", data: answer });
    expect(done).toMatchObject({ conversationId: "c", running: null, turns: [{ question: "Why?", answer }] });
  });

  it("keeps the question after an error, so that it can be asked again", () => {
    const failed = state(
      { event: "ask", key: "k", question: "Why?" },
      { event: "error", data: { detail: "Broken" } },
    );
    expect(failed).toMatchObject({
      problem: "Broken",
      running: null,
      turns: [{ question: "Why?", answer: null }],
    });
    expect(fileChatReducer(failed, { event: "retry" })).toMatchObject({ problem: "", turns: [{ key: "k" }] });
  });

  it.each([
    ["NOT_IN", "", ""],
    ["NOT_IN_FILES\nBut [1].", "The texts do not answer this directly, but they say:\n\nBut [1].", ""],
    ["NOT_IN_FILESNOT_IN", "", ""],
    ["Not every file", "Not every file", ""],
    // The second call of the model writes on directly behind the word.
    ["NOT_IN_FILES--", "", ""],
    ["NOT_IN_FILES---\nAsk your broker.", "", "Ask your broker."],
    ["Three years [1].\n--", "Three years [1].", ""],
    ["Three years [1].\n---\n- Keep a copy.", "Three years [1].", "- Keep a copy."],
    ["---\nHello! What do you export?", "", "Hello! What do you export?"],
  ])("never shows the word for nothing or the line of the advice: %s", (draft, facts, advice) => {
    expect(visibleDraft(draft)).toEqual([facts, advice]);
  });

  it("reads the events of our service and those of the model", () => {
    expect(parseAnswerEvent('event: answer\ndata: {"id":"1"}')).toEqual({
      event: "answer",
      data: { id: "1" },
    });
    expect(parseAnswerEvent('data: {"choices":[{"delta":{"content":"Yes"}}]}')).toEqual({
      event: "words",
      data: "Yes",
    });
    expect(parseAnswerEvent('data: {"response":"Yes"}')).toEqual({ event: "words", data: "Yes" });
    for (const nothing of ["data: [DONE]", 'data: {"choices":[]}', ": waiting"]) {
      expect(parseAnswerEvent(nothing)).toBeNull();
    }
  });
});
