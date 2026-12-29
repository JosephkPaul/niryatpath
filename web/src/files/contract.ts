/** What the browser and the service in `edge/` say to each other about a user's own PDFs. Only types, limits and one word. */

export const LIMITS = {
  bytes: 50 * 1024 * 1024,
  pages: 1500,
  /** Of one user. Ten users together stay below the 5 GB that the storage offers. */
  files: 40,
  bytesOfAll: 400 * 1024 * 1024,
  /** Passages in one request. More would need too much computing time at once. */
  batch: 12,
  passageLength: 1600,
  question: 1000,
} as const;

/** The model answers with this word alone when the passages do not help. People never see it. */
export const NOT_IN_FILES = "NOT_IN_FILES";
/** What people read instead of that word. */
export const NOTHING_FOUND = "The texts that I searched do not answer this question.";
/** The same, if they say something that helps. */
export const NOT_DIRECTLY = "The texts do not answer this directly, but they say:";

/**
 * This line divides an answer. Above it is what the texts say, with a source behind every statement. Below it is advice: what the
 * person can do next, a question back, and up to three replies to tap. The advice has no source, and the page says so.
 */
export const DIVIDER = "---";
/** A model sometimes writes on directly behind NOT_IN_FILES. */
const DIVIDING = new RegExp(`(?:^|\\n|(?<=${NOT_IN_FILES}))[ \\t]*-{3,}[ \\t]*(?=\\n|$)`);

/** What the texts say, and the advice. Either can be empty: a greeting needs no law. */
export function divide(text: string): [facts: string, advice: string] {
  const [facts = "", ...others] = text.split(DIVIDING);
  return [facts.trim(), others.join("\n").trim()];
}

/** The advice without the replies to tap, and these replies. Each stands on a line of its own behind ">". */
export function withReplies(advice: string): [advice: string, replies: string[]] {
  const lines = advice.split("\n");
  const isReply = (line: string) => line.trimStart().startsWith(">");
  const replies = lines.filter(isReply).map((line) => line.replace(/^[\s>]+/, "").trim());
  const others = lines.filter((line) => !isReply(line));
  return [others.join("\n").trim(), replies.filter(Boolean)];
}

/** Left, top, width and height as parts of the page, so they fit every zoom. */
export type Box = [left: number, top: number, width: number, height: number];

export interface Passage {
  /** Counts from 1, as in every PDF viewer. */
  page: number;
  /** The nearest heading above, such as "Article 3.18 Statement on origin". */
  heading: string;
  text: string;
  boxes: Box[];
  /** Read from a picture, so letters and numbers can be wrong. */
  scanned: boolean;
}

export interface NewFile {
  name: string;
  bytes: number;
  pages: number;
}

export interface OwnFile extends NewFile {
  id: string;
  scanned_pages: number;
  /** "reading" until all passages have arrived. Only a ready file is searched. */
  status: "reading" | "ready";
  /** Passages that have already arrived. An interrupted upload goes on from here. */
  passages: number;
  created_at: string;
}

export interface UploadTicket {
  file: OwnFile;
  /** Takes the PDF with one PUT, for ten minutes. */
  upload_url: string;
}

/** What is left of the free limits. */
export interface Allowance {
  questions_left: number;
  questions: number;
  bytes_used: number;
  bytes: number;
  /** False when the monthly traffic is used up. Questions still work then. */
  can_open: boolean;
}

export interface FileList {
  files: OwnFile[];
  allowance: Allowance;
}

export interface Question {
  question: string;
  conversation_id?: string | null;
  /** Empty or missing: search in all files of the user. */
  file_ids?: string[];
  /** Search in the agreement and the EU laws too. */
  official: boolean;
}

/** A passage behind an answer. `number` is the [1] in the text. */
export interface FileSource {
  number: number;
  file_id: string;
  file_name: string;
  /** 0 in an official text that is a web page and has no pages. */
  page: number;
  heading: string;
  text: string;
  boxes: Box[];
  scanned: boolean;
  /** Official texts open at their publisher. Empty for a user's own file. */
  url: string;
}

export type Outcome =
  | "answered"
  /** The files do not say it. */
  | "not_found"
  /** Only advice or a question back, for example after a greeting or when the problem is not clear yet. */
  | "talk"
  /** The free limit of the day is used up, so there are only the passages. */
  | "passages_only";

export interface FileAnswer {
  id: string;
  conversation_id: string;
  question: string;
  text: string;
  outcome: Outcome;
  sources: FileSource[];
  /** Sentences that were taken out, because they had a number or a source that no passage contains. */
  removed: number;
  created_at: string;
}

/** The day of the present text on the privacy page. */
export const PRIVACY_VERSION = "2026-12-30";

/** May the operator read the chats of this person? Null: they have not seen the notice about it yet, which counts as no. */
export interface ChatChoice {
  may_read: boolean | null;
}

export interface FileConversation {
  id: string;
  title: string;
  updated_at: string;
}

export interface Person {
  id: string;
  email: string;
  name: string;
  is_staff: boolean;
}

/** One free limit of a service, for the operator's page about the free services. */
export interface Meter {
  name:
    | "ai_units"
    | "requests"
    | "compute"
    | "database"
    | "pdfs"
    | "traffic"
    | "actions"
    | "artifacts"
    | "server_hours"
    | "server_traffic"
    | "builds"
    | "emails";
  /** Null when nobody can read it. */
  used: number | null;
  limit: number;
  /** The service itself, or only this app, which does not see everything. */
  counted_by: "service" | "app" | null;
  /** The time that the limit is for. Null for storage, which never starts again. */
  since: string | null;
  resets: string | null;
}

export type Reading =
  | "read"
  /** Its key was never entered. */
  | "no_key"
  /** The service does not accept the key, for example because it has run out. */
  | "refused"
  /** The service did not answer, or not with numbers. */
  | "silent"
  /** The service offers no way to read its numbers. */
  | "not_offered";

export interface FreeService {
  name: "cloudflare" | "neon" | "github" | "render" | "gmail" | "databricks";
  reading: Reading;
  meters: Meter[];
}

/** The programs for duties and origin sleep when nobody uses them. */
export interface ToolState {
  ready: boolean;
}
