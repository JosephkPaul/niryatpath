import { describe, expect, test } from "vitest";
import { bareNumbers, factsIn } from "../src/numbers.ts";

/** Values, unit, and whether it is small. */
const read = (text: string) =>
  factsIn(text).map(({ values, unit, isSmall }) => [values.join(" or "), unit, isSmall]);

describe("numbers as people write them", () => {
  test.each([
    ["three years", "3", "year", true],
    ["twenty days", "20", "day", true],
    ["twenty-four months", "24", "month", true],
    ["thirty five weeks", "35", "week", true],
    ["३ years", "3", "year", true],
    ["१२ %", "12", "%", false],
    ["12 per cent", "12", "%", false],
    ["10 working days", "10", "working", false],
    ["3¹ years", "3", "year", true],
    ["2nd day", "2", "day", true],
    ["Rs. 500", "500", "₹", false],
    ["500 rupees", "500", "₹", false],
    ["₹ 1,00,000", "100000", "₹", false],
    ["two lakh", "200000", "₹", false],
    ["1.5 lakh rupees", "150000", "₹", false],
    ["2 crore", "20000000", "₹", false],
    ["INR 2,50,000.50", "250000.5", "₹", false],
    ["$ 20", "20", "$", false],
    ["1.234.567 €", "1234567", "€", false],
    ["0,5 mg/kg", "0.5", "mg/kg", false],
    ["03.50 kg", "3.5", "kg", false],
    ["10 000 kg", "10000", "kg", false],
    ["2027", "2027", "", false],
  ])("%s", (text, value, unit, isSmall) => expect(read(text)).toEqual([[value, unit, isSmall]]));

  test("a point or a comma before three digits has two meanings", () => {
    expect(read("EUR 1.000")).toEqual([["1000 or 1", "€", false]]);
    expect(read("EUR 1,000")).toEqual([["1000 or 1", "€", false]]);
  });

  test.each(["31/10/2017", "31-10-2017", "31.10.2017", "31 October 2017", "31st Oct 2017"])(
    "the date %s",
    (text) => expect(read(`until ${text}`)).toEqual([["2017-10-31", "date", false]]),
  );

  test("the year of a date is not a second number, and what follows is", () => {
    expect(read("12 May 2027 and 5 days")).toEqual([
      ["2027-5-12", "date", false],
      ["5", "day", true],
    ]);
    expect(read("5 toys 2027")).toEqual([
      ["5", "", true],
      ["2027", "", false],
    ]);
  });

  test("numbers of places and of lists are no amounts", () => {
    expect(read("Article 3.18")).toEqual([["3.18", "place", false]]);
    expect(read("Articles 3 and 14")).toEqual([
      ["3", "place", true],
      ["14", "place", false],
    ]);
    expect(read("under 12) goods and (11) toys")).toEqual([
      ["12", "place", false],
      ["11", "place", false],
    ]);
    // A bracket directly behind a unit or inside a word is no list.
    expect(read("abc12) goods")).toEqual([["12", "", false]]);
  });

  test("a customs code is one number in all its forms", () => {
    for (const code of ["09012100", "0901 21 00", "0901.21.00"])
      expect(read(code)).toEqual([["9012100", "", false]]);
    expect(read("0901.21.00.10")).toEqual([["901210010", "", false]]);
  });
});

test("whoever knows a code also knows its chapter, but not from any other long number", () => {
  // The zero in front is gone on both sides, so "0901" fits "901".
  expect([...bareNumbers("0901210010")].sort()).toEqual(["901", "90121", "9012100", "901210010"]);
  expect([...bareNumbers("4711 and 1.000 and १२")].sort()).toEqual(["1", "1000", "12", "4711"]);
  expect([...bareNumbers("no number")]).toEqual([]);
});
