/** Plays the services that say how much of their free limits is used. The answers have the shape that their documentation shows. */

interface Answer {
  status: number;
  body: unknown;
}

const now = new Date();
const start = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth())).toISOString();
const end = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1)).toISOString();

const sample: Record<string, Answer> = {
  "api.cloudflare.com": {
    status: 200,
    body: {
      data: {
        viewer: {
          accounts: [{ models: [{ sum: { totalNeurons: 2431.5 } }], requests: [{ sum: { requests: 812 } }] }],
        },
      },
      errors: null,
    },
  },
  "console.neon.tech": {
    status: 200,
    body: {
      project: {
        compute_time_seconds: 305_280,
        data_transfer_bytes: 1_240_000_000,
        consumption_period_start: start,
        consumption_period_end: end,
      },
    },
  },
  "api.github.com": {
    status: 200,
    body: {
      usageItems: [
        { product: "actions", unitType: "Minutes", quantity: 2050, grossAmount: 12.3 },
        { product: "actions", unitType: "GigabyteHours", quantity: 74.4, grossAmount: 0.02 },
        { product: "copilot", unitType: "Requests", quantity: 3, grossAmount: 9 },
      ],
    },
  },
};

/** A test may replace an answer. */
export const usage: { answers: Record<string, Answer>; seen: string[] } = {
  answers: { ...sample },
  seen: [],
};

export function resetUsage(): void {
  usage.answers = { ...sample };
  usage.seen = [];
}

export function usageAnswer(url: URL, key: string | undefined): Answer {
  const [, , host = "", ...path] = url.pathname.split("/");
  usage.seen.push(`${host}/${path.join("/")}${url.search}`);
  if (key !== "Bearer local-usage-key") return { status: 401, body: { message: "Bad credentials" } };
  return usage.answers[host] ?? { status: 404, body: {} };
}
