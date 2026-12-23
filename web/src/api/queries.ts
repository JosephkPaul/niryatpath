/** Every read of the app in one place. The keys tell React Query what to refresh after a change. */

import { queryOptions } from "@tanstack/react-query";
import { ApiError, api, type Schema } from "./client";

const HOUR = 3_600_000;

export type OpportunityFilter = {
  sector?: string;
  sort?: "score" | "saving" | "market" | "india" | "growth";
  only_with_saving?: boolean;
  limit?: number;
  offset?: number;
};

export const queries = {
  agreement: () =>
    queryOptions({ queryKey: ["agreement"], queryFn: () => api.get("/api/v1/agreement"), staleTime: HOUR }),

  /** null means "not signed in", which is a normal state and not an error. */
  account: () =>
    queryOptions({
      queryKey: ["account"],
      queryFn: async (): Promise<Schema["Account"] | null> => {
        try {
          return await api.get("/api/v1/auth/me");
        } catch (error) {
          if (error instanceof ApiError && error.status === 401) return null;
          throw error;
        }
      },
      staleTime: 5 * 60_000,
    }),

  search: (q: string) =>
    queryOptions({
      queryKey: ["search", q],
      queryFn: () => api.get("/api/v1/products/search", { query: { q } }),
      enabled: q.trim().length >= 2,
      staleTime: HOUR,
    }),

  product: (code: string) =>
    queryOptions({
      queryKey: ["product", code],
      queryFn: () => api.get("/api/v1/products/{code}", { path: { code } }),
      enabled: code.length >= 6,
      staleTime: HOUR,
    }),

  requirements: (code: string) =>
    queryOptions({
      queryKey: ["requirements", code],
      queryFn: () => api.get("/api/v1/requirements/{code}", { path: { code } }),
      staleTime: HOUR,
    }),

  originRules: (code: string) =>
    queryOptions({
      queryKey: ["origin-rules", code],
      queryFn: () => api.get("/api/v1/origin/rules/{code}", { path: { code } }),
      enabled: code.length >= 6,
      staleTime: HOUR,
    }),

  /** The origin check in questions: a verdict, or the one question that decides it. */
  originGuide: (facts: Schema["Case"]) =>
    queryOptions({
      queryKey: ["origin-guide", facts],
      queryFn: () => api.post("/api/v1/origin/guide", { body: { case: facts } }),
      enabled: (facts.hs_code ?? "").length >= 6,
      staleTime: HOUR,
    }),

  originCheck: (body: Schema["OriginCheckRequest-Input"]) =>
    queryOptions({
      queryKey: ["origin-check", body],
      queryFn: () => api.post("/api/v1/origin/check", { body }),
      staleTime: HOUR,
    }),

  savings: (body: Schema["SavingsRequest"]) =>
    queryOptions({
      queryKey: ["savings", body],
      queryFn: () => api.post("/api/v1/savings", { body }),
      staleTime: HOUR,
    }),

  landedCost: (body: Schema["LandedCostRequest"]) =>
    queryOptions({
      queryKey: ["landed-cost", body],
      queryFn: () => api.post("/api/v1/landed-cost", { body }),
      staleTime: HOUR,
    }),

  countries: () =>
    queryOptions({ queryKey: ["countries"], queryFn: () => api.get("/api/v1/countries"), staleTime: HOUR }),

  sectors: () =>
    queryOptions({ queryKey: ["sectors"], queryFn: () => api.get("/api/v1/sectors"), staleTime: HOUR }),

  opportunities: (filter: OpportunityFilter) =>
    queryOptions({
      queryKey: ["opportunities", filter],
      queryFn: () => api.get("/api/v1/opportunities", { query: filter }),
      staleTime: HOUR,
    }),

  myProducts: () =>
    queryOptions({ queryKey: ["my", "products"], queryFn: () => api.get("/api/v1/my/products") }),

  myProduct: (id: string) =>
    queryOptions({
      queryKey: ["my", "products", id],
      queryFn: () => api.get("/api/v1/my/products/{product_id}", { path: { product_id: id } }),
      enabled: id !== "",
    }),

  statements: () =>
    queryOptions({ queryKey: ["my", "statements"], queryFn: () => api.get("/api/v1/my/statements") }),

  /** Plans are written in the background, so ask again while one is not finished. */
  plans: () =>
    queryOptions({
      queryKey: ["my", "plans"],
      queryFn: () => api.get("/api/v1/my/plans"),
      refetchInterval: (query) =>
        query.state.data?.some((plan) => plan.status === "queued" || plan.status === "running")
          ? 2_000
          : false,
    }),

  plan: (id: string) =>
    queryOptions({
      queryKey: ["my", "plans", id],
      queryFn: () => api.get("/api/v1/my/plans/{plan_id}", { path: { plan_id: id } }),
    }),

  /** What this installation can hear and read. Without an answer the page simply offers no microphone. */
  abilities: () =>
    queryOptions({
      queryKey: ["abilities"],
      queryFn: () => api.get("/api/v1/assistant/abilities"),
      staleTime: HOUR,
    }),

  conversations: () =>
    queryOptions({ queryKey: ["conversations"], queryFn: () => api.get("/api/v1/assistant/conversations") }),

  /** The page keeps this one up to date by itself, so that a way back from another page needs no waiting. */
  conversation: (id: string) =>
    queryOptions({
      queryKey: ["conversation", id],
      queryFn: () =>
        api.get("/api/v1/assistant/conversations/{conversation_id}", { path: { conversation_id: id } }),
    }),
};
