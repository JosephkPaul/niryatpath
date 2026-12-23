/** The form of the origin check with exact numbers. It keeps texts, as people type them, and turns them into a request. */

import type { Schema } from "~/api/client";
import type { Facts } from "./facts";
import { toNumber } from "./format";

type Material = Schema["MaterialInput-Input"];

export interface MaterialRow {
  key: number;
  name: string;
  hsCode: string;
  origin: Material["origin"];
  value: string;
}

export interface OriginForm {
  code: string;
  ruleId: string | null;
  exWorks: string;
  fob: string;
  weight: string;
  operations: string[];
  materials: MaterialRow[];
}

const EMPTY: Omit<MaterialRow, "key"> = { name: "", hsCode: "", origin: "NON_ORIGINATING", value: "" };

export function emptyMaterial(rows: readonly MaterialRow[]): MaterialRow {
  return { ...EMPTY, key: Math.max(0, ...rows.map((row) => row.key)) + 1 };
}

/** Starts with the saved product, or with what the user said in the conversation or tapped in the questions. */
export function startForm(
  rules: Schema["OriginRulesResponse"],
  saved: Schema["SavedProduct"] | null,
  facts: Facts,
): OriginForm {
  const materials: Omit<MaterialRow, "key">[] = saved
    ? saved.materials.map(({ name, hs_code, origin, value }) => ({ name, hsCode: hs_code, origin, value }))
    : (facts.materials ?? []).map(({ name, hs_code = "", origin }) => ({
        ...EMPTY,
        name,
        hsCode: hs_code,
        origin: origin === "india" || origin === "eu" ? "ORIGINATING" : "NON_ORIGINATING",
      }));
  return {
    code: saved?.code ?? (facts.hs_code?.slice(0, 8) || rules.hs_code),
    ruleId: (saved?.rule_id ?? facts.rule_id) || (rules.rules[0]?.id ?? null),
    exWorks: saved?.ex_works_price ?? "",
    fob: saved?.fob_price ?? "",
    weight: saved?.net_weight_kg ?? "",
    operations: saved?.operations ?? facts.operations ?? [],
    materials: (materials.length > 0 ? materials : [EMPTY]).map((row, index) => ({ ...row, key: index + 1 })),
  };
}

const digits = (text: string) => text.replace(/\D/g, "");
const isEmpty = (row: MaterialRow) => !row.name.trim() && !row.hsCode.trim() && !row.value.trim();

/** Rules compare codes and values, so the check needs both for every material. A row that nobody touched is no material. */
export function isComplete(form: OriginForm): boolean {
  const rows = form.materials.filter((row) => !isEmpty(row));
  return (
    rows.length > 0 &&
    rows.every((row) => digits(row.hsCode).length >= 2 && (toNumber(row.value) ?? -1) >= 0)
  );
}

export function toRequest(form: OriginForm, unnamed: string): Schema["OriginCheckRequest-Input"] {
  return {
    hs_code: form.code,
    rule_id: form.ruleId,
    // 0 is no price. The check says what is missing instead.
    ex_works_price: toNumber(form.exWorks) || null,
    fob_price: toNumber(form.fob) || null,
    net_weight_kg: toNumber(form.weight) || null,
    operations: form.operations,
    materials: form.materials
      .filter((row) => !isEmpty(row))
      .map((row, index) => ({
        name: row.name.trim() || `${unnamed} ${index + 1}`,
        hs_code: digits(row.hsCode),
        origin: row.origin,
        value: toNumber(row.value) ?? 0,
        proof_of_origin: row.origin !== "NON_ORIGINATING",
      })),
  };
}
