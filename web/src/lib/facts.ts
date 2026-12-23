/**
 * What the app knows about the export of this user, for all pages at once. It starts with the last conversation, so
 * nobody has to type a thing twice, and what people change on one page holds on the others.
 */

import { type QueryClient, queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Schema } from "~/api/client";
import { queries } from "~/api/queries";

export type Facts = Schema["Case"];

interface Known {
  facts: Facts;
  /** When this was said or tapped. The newest statement wins, whether it comes from a page or a conversation. */
  since: number;
}

const NOTHING: Known = { facts: {}, since: 0 };
/** Below "conversations", so a new message refreshes it and a sign-out removes it. */
const KEY = ["conversations", "facts"];

async function lastConversation(client: QueryClient): Promise<Known> {
  const conversations = await api.get("/api/v1/assistant/conversations");
  // The newest one can be about something general. Then the one before still says what the user sells.
  for (const { id, updated_at } of conversations.slice(0, 3)) {
    const messages = await client.fetchQuery({ ...queries.conversation(id), staleTime: 60_000 });
    const facts = messages.findLast((message) => message.details?.case?.hs_code)?.details?.case;
    if (facts) return { facts, since: Date.parse(updated_at) };
  }
  return NOTHING;
}

const knownFacts = queryOptions({
  queryKey: KEY,
  queryFn: async ({ client }) => {
    const found = await lastConversation(client);
    const current = client.getQueryData<Known>(KEY) ?? NOTHING;
    return current.since > found.since ? current : found;
  },
  staleTime: Number.POSITIVE_INFINITY,
  gcTime: Number.POSITIVE_INFINITY,
});

/** The facts that hold for one product. The country of the buyer is also a good guess for another product. */
export function factsAbout(code: string, facts: Facts): Facts {
  const known = facts.hs_code ?? "";
  if (known.slice(0, 6) === code.slice(0, 6)) {
    return { ...facts, hs_code: code.length > known.length ? code : known };
  }
  const { destination } = facts;
  return { hs_code: code, ...(destination && { destination, known_from: { destination: "assumed" } }) };
}

/** Adds what the user tapped or typed on a page. */
export function withFacts(facts: Facts, update: Facts): Facts {
  const sources = Object.keys(update).map((name) => [name, "tapped" as const]);
  return { ...facts, ...update, known_from: { ...facts.known_from, ...Object.fromEntries(sources) } };
}

export interface KnownFacts {
  facts: Facts;
  /** False until it is clear whether there is a conversation to start from. */
  isReady: boolean;
  /** Everything at once, for example after an answer in the origin check. */
  replace: (facts: Facts) => void;
  change: (update: Facts) => void;
}

/** The facts about `code`, or about the product that the user talked about last. */
export function useFacts(code = ""): KnownFacts {
  const client = useQueryClient();
  const account = useQuery(queries.account());
  const { data = NOTHING, isFetching } = useQuery({ ...knownFacts, enabled: Boolean(account.data) });
  const facts = code ? factsAbout(code, data.facts) : data.facts;
  const replace = (next: Facts) => {
    client.setQueryData<Known>(KEY, { facts: next, since: Date.now() });
  };
  return {
    facts,
    isReady: !account.isPending && !isFetching,
    replace,
    change: (update: Facts) => replace(withFacts(facts, update)),
  };
}

export interface Shipment {
  destination: string;
  value: number;
  /** null if nobody said it and there is no usual price for the product. */
  weight: number | null;
  isAssumed: { destination: boolean; value: boolean; weight: boolean };
}

/** The shipment to calculate with. The assistant assumes the same: Germany, EUR 10,000 and the usual price per kg. */
export function shipmentOf(facts: Facts, eurPerKg?: number | null): Shipment {
  const from = facts.known_from ?? {};
  const value = facts.value_eur ?? 10_000;
  const said = from.net_weight_kg === "assumed" ? null : (facts.net_weight_kg ?? null);
  const usual = eurPerKg ? Math.max(Math.round(value / eurPerKg), 1) : null;
  return {
    destination: facts.destination || "DE",
    value,
    weight: said ?? usual,
    isAssumed: {
      destination: !facts.destination || from.destination === "assumed",
      value: !facts.value_eur || from.value_eur === "assumed",
      weight: said === null,
    },
  };
}

/** The answers of the origin check, as people see them. Each one can stand in several fields. */
export const ANSWERS = {
  grown: ["wholly_obtained"],
  materials: ["materials", "all_indian", "foreign_share_pct"],
  work: ["operations"],
} as const satisfies Record<string, (keyof Facts)[]>;
export type AnswerName = keyof typeof ANSWERS;

/** Without an answer the origin check asks for it again. What it concluded from the answers has to go as well. */
export function withoutAnswers(facts: Facts, names: AnswerName[]): Facts {
  const gone = new Set<string>([
    ...names.flatMap((name) => ANSWERS[name]),
    "rule_id",
    "unsure",
    "verdict",
    "criterion",
  ]);
  const keep = <T extends object>(fields: T) =>
    Object.fromEntries(Object.entries(fields).filter(([name]) => !gone.has(name)));
  return { ...keep(facts), known_from: keep(facts.known_from ?? {}) };
}
