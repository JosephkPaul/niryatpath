/** Everything that the service needs from outside. Names in capitals are variables and secrets of the Worker. */
export interface Env {
  ASSETS: Fetcher;
  AI?: Ai;

  /** Pooled address of the database, for the role "niryat_edge". */
  DATABASE_URL: string;
  /** Signs the session. The Python API has the same one, so one sign-in is enough for both. */
  JWT_SECRET: string;

  STORAGE_ENDPOINT: string;
  STORAGE_BUCKET: string;
  STORAGE_REGION: string;
  STORAGE_KEY_ID: string;
  STORAGE_SECRET: string;

  /** A Gmail address and its app password. It sends the sign-in codes. */
  MAIL_USER?: string;
  MAIL_PASSWORD?: string;

  /** The Python API and the Java rules engine, and the key without which they answer nobody. */
  API_URL: string;
  ENGINE_URL: string;
  EDGE_KEY: string;

  /** Only on a developer's computer: the address of dev/local.ts, which plays database, storage and models. */
  LOCAL_URL?: string;
}
