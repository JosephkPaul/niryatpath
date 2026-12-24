/** PostgreSQL over HTTP. Every call is one transaction, and row-level security knows for whom. */

import { neon, neonConfig, types } from "@neondatabase/serverless";
import type { Env } from "./env.ts";

export interface Statement {
  text: string;
  values: unknown[];
}

export type Row = Record<string, unknown>;

/** Values travel beside the text and never inside it: sql`SELECT ${id}` becomes "SELECT $1". */
export function sql(parts: TemplateStringsArray, ...values: unknown[]): Statement {
  return { text: parts.reduce((all, part, index) => `${all}$${index}${part}`), values };
}

const INT8 = 20;
const NUMERIC = 1700;
const TIMESTAMP = 1184;
/** Our counts are far below the limit of a JavaScript number, and dates go on to the browser as text. */
const PARSERS = {
  getTypeParser: ((type: number, format?: "text") => {
    if (type === INT8 || type === NUMERIC) return Number;
    if (type === TIMESTAMP) return (value: string) => new Date(value).toISOString();
    return types.getTypeParser(type, format);
  }) as typeof types.getTypeParser,
};

export class Database {
  readonly #run: ReturnType<typeof neon>;

  constructor(env: Env) {
    if (env.LOCAL_URL) neonConfig.fetchEndpoint = `${env.LOCAL_URL}/sql`;
    this.#run = neon(env.DATABASE_URL);
  }

  /** Runs the statements in one transaction. `person` is whose rows they may see, null for nobody's. */
  async all(person: string | null, ...statements: Statement[]): Promise<Row[][]> {
    const who = sql`SELECT set_config('niryat.user', ${person ?? ""}, true)`;
    const results = await this.#run.transaction(
      [who, ...statements].map(({ text, values }) => this.#run.query(text, values, { types: PARSERS })),
    );
    return (results as Row[][]).slice(1);
  }

  async rows<T = Row>(person: string | null, statement: Statement): Promise<T[]> {
    const [rows = []] = await this.all(person, statement);
    return rows as T[];
  }

  async row<T = Row>(person: string | null, statement: Statement): Promise<T | undefined> {
    return (await this.rows<T>(person, statement))[0];
  }
}
