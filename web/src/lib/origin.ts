/** The origin form keeps texts, as people type them. This module turns them into a request and back. */

import type { Schema } from "~/api/client";
import { toNumber } from "./format";

type Origin = Schema["MaterialInput-Input"]["origin"];

export interface MaterialRow {
  key: number;
  name: string;
  hsCode: string;
  origin: Origin;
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

export function emptyMaterial(rows: readonly MaterialRow[]): MaterialRow {
  const key = Math.max(0, ...rows.map((row) => row.key)) + 1;
  return { key, name: "", hsCode: "", origin: "NON_ORIGINATING", value: "" };
}

export function startForm(
  rules: Schema["OriginRulesResponse"],
  saved: Schema["SavedProduct"] | null,
): OriginForm {
  return {
    code: saved?.code ?? rules.hs_code,
    ruleId: saved?.rule_id ?? rules.rules[0]?.id ?? null,
    exWorks: saved?.ex_works_price ?? "",
    fob: saved?.fob_price ?? "",
    weight: saved?.net_weight_kg ?? "",
    operations: saved?.operations ?? [],
    materials: (saved?.materials ?? []).map((material, index) => ({
      key: index + 1,
      name: material.name,
      hsCode: material.hs_code,
      origin: material.origin,
      value: material.value,
    })),
  };
}

export function toRequest(form: OriginForm, unnamed: string): Schema["OriginCheckRequest"] {
  return {
    hs_code: form.code,
    rule_id: form.ruleId,
    ex_works_price: toNumber(form.exWorks) ?? null,
    fob_price: toNumber(form.fob) ?? null,
    net_weight_kg: toNumber(form.weight) ?? null,
    operations: form.operations,
    materials: form.materials.map((row, index) => ({
      name: row.name.trim() || `${unnamed} ${index + 1}`,
      hs_code: row.hsCode.replace(/\D/g, ""),
      origin: row.origin,
      value: toNumber(row.value) ?? 0,
      proof_of_origin: row.origin !== "NON_ORIGINATING",
    })),
  };
}
