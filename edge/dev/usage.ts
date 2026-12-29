/** Plays the services that say how much of their free limits is used. The answers have the shape that their documentation shows. */

interface Answer {
  status: number;
  body: unknown;
}

const now = new Date();
const start = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth())).toISOString();
const end = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1)).toISOString();

const item = (unitType: string, quantity: number, grossAmount: number, repositoryName: string) => ({
  product: "actions",
  unitType,
  quantity,
  grossAmount,
  repositoryName,
});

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
  "api.github.com/users/local/repos": { status: 200, body: [{ name: "open" }] },
  "api.github.com": {
    status: 200,
    body: {
      usageItems: [
        item("Minutes", 2050, 12.3, "local/copies"),
        item("GigabyteHours", 74.4, 0.02, "local/copies"),
        item("Minutes", 5000, 30, "local/open"),
        item("GigabyteHours", 744, 0.2, "open"),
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
  const address = `${host}/${path.join("/")}`;
  usage.seen.push(`${address}${url.search}`);
  if (key !== "Bearer local-usage-key") return { status: 401, body: { message: "Bad credentials" } };
  return usage.answers[address] ?? usage.answers[host] ?? { status: 404, body: {} };
}
