/** The texts of the page about the free services. Only the operator reads them. */

import type { FreeService, Meter } from "./contract";

const GB = 1e9;
const number = (value: number, digits = 0) =>
  value.toLocaleString("en-IN", { maximumFractionDigits: digits });
const count = (value: number) => number(value);
const hours = (value: number) => `${number(value, 1)} hours`;
const minutes = (value: number) => `${number(value)} minutes`;
/** From 0.1 GB in GB, below in MB. */
const space = (bytes: number) =>
  bytes >= GB / 10 ? `${number(bytes / GB, 2)} GB` : `${number(bytes / 1e6, 1)} MB`;

interface MeterText {
  title: string;
  amount: (value: number) => string;
  /** What happens when nothing is left: the end of a sentence. */
  after: string;
}

export const meterTexts: Record<Meter["name"], MeterText> = {
  ai_units: {
    title: "AI units for questions and new PDFs",
    amount: count,
    after: "the app shows the passages without a written answer",
  },
  requests: { title: "Requests to the app", amount: count, after: "the app stops" },
  compute: {
    title: "Computing hours of the database",
    amount: hours,
    after: "the database stops, and the app with it",
  },
  database: { title: "Text in the database", amount: space, after: "nothing new can be saved" },
  pdfs: { title: "Stored PDFs", amount: space, after: "no new PDFs can be added" },
  traffic: {
    title: "Traffic of the database and the PDFs",
    amount: space,
    after: "the database stops, and the app with it",
  },
  actions: {
    title: "Minutes for private projects, such as the nightly copies",
    amount: minutes,
    after: "GitHub makes no nightly copies, but tests and releases go on, because this project is public",
  },
  artifacts: {
    title: "Space for nightly copies, spread over the month",
    amount: space,
    after: "GitHub keeps no new copies",
  },
  server_hours: { title: "Running hours of both tools", amount: hours, after: "both tools stop" },
  server_traffic: { title: "Traffic of both tools", amount: space, after: "both tools stop" },
  builds: {
    title: "Minutes for building the tools",
    amount: minutes,
    after: "new versions of the tools cannot be built",
  },
  emails: {
    title: "Emails with codes and invitations",
    amount: count,
    after: "nobody gets a sign-in code for up to 24 hours",
  },
};

interface ServiceText {
  title: string;
  use: string;
  /** Its own page with the numbers, or with the rules if it shows no numbers. */
  url: string;
  link: string;
  /** Why the service cannot be read. */
  closed?: string;
}

export const serviceTexts: Record<FreeService["name"], ServiceText> = {
  cloudflare: {
    title: "Cloudflare",
    use: "The website and the AI models",
    url: "https://dash.cloudflare.com/?to=/:account/ai/workers-ai",
    link: "Usage at Cloudflare",
  },
  neon: {
    title: "Neon",
    use: "Accounts, answers and PDFs",
    url: "https://console.neon.tech/app/projects",
    link: "Usage at Neon",
  },
  github: {
    title: "GitHub",
    use: "Code, tests, releases and nightly copies",
    url: "https://github.com/settings/billing/usage",
    link: "Usage at GitHub",
  },
  render: {
    title: "Render",
    use: "The duty and origin tools",
    url: "https://dashboard.render.com/billing#included-usage",
    link: "Usage at Render",
    closed:
      "Render does not let the app read these numbers. Its own page shows them, and Render sends you an email before a limit is reached.",
  },
  gmail: {
    title: "Gmail",
    use: "Sends the codes and invitations",
    url: "https://support.google.com/mail/answer/22839",
    link: "Rules of Gmail",
    closed: "Gmail shows no number, so the app counts the emails that it sends.",
  },
  databricks: {
    title: "Databricks",
    use: "The data platform. The live app does not need it",
    url: "https://docs.databricks.com/aws/en/getting-started/free-edition-limitations",
    link: "Limits of the free edition",
    closed:
      "Databricks has a daily limit, but publishes no number and offers no way to read it. When it is used up, its computers pause until the next day, and your data stay.",
  },
};

const moment = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "long",
  hour: "numeric",
  minute: "2-digit",
  timeZone: "Asia/Kolkata",
});
const day = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "long", timeZone: "Asia/Kolkata" });

const SETUP = "live-setup.cmd <account ID> usage";

export const servicesTexts = {
  title: "Free services",
  lead: "What NiryatPath uses of each free plan, and what is left. No service has a payment card, so nothing can cost money: a service that is used up stops. All times are Indian time.",
  readAt: (time: Date) => `Read on ${moment.format(time)}.`,
  again: "Read again",
  attention: "This needs your attention",
  allFine: "Nothing that the app can read is close to its limit.",
  left: (amount: string) => `${amount} left`,
  used: (used: string, limit: string) => `${used} of ${limit} used.`,
  onlyLimit: (limit: string, isDaily: boolean) => `Free: ${limit} ${isDaily ? "a day" : "a month"}`,
  unread: "Not readable",
  resets: (time: string) => `Starts again on ${moment.format(new Date(time))}.`,
  never: "Gets free only when something is deleted.",
  close: "Close to the limit",
  usedUp: "Used up",
  usedUpUntil: (time: string | null, after: string) =>
    time ? `used up. Until ${moment.format(new Date(time))}, ${after}.` : `used up. Now ${after}.`,
  nearly: (percent: number, after: string) => `${percent} % used. When nothing is left, ${after}.`,
  runsOut: (time: Date) => `If it goes on like this, it is used up around ${day.format(time)}.`,
  byApp: {
    ai_units: "Counted by the app itself. What else uses the account is missing.",
    traffic: "Only the PDFs that people opened. The traffic of the database is missing.",
  } as Partial<Record<Meter["name"], string>>,
  byService: {
    traffic: "Neon's number, and the PDFs that the app has counted.",
  } as Partial<Record<Meter["name"], string>>,
  noKey: (service: string) =>
    `${service} is not connected yet. It needs a key that can only read. Enter it with “${SETUP}”. It works after the next release.`,
  refused: (service: string) =>
    `${service} does not accept the key any more. It may have run out. Enter a new one with “${SETUP}”.`,
  silent: (service: string) =>
    `${service} did not answer with its numbers. Try again later, or look at its own page.`,
};
