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

  /**
   * For the operator's page about the free services, see services.ts. These keys can only read numbers. All are optional: without
   * them the page shows what the app counts itself.
   */
  CLOUDFLARE_ACCOUNT_ID?: string;
  USAGE_KEY_CLOUDFLARE?: string;
  NEON_PROJECT_ID?: string;
  USAGE_KEY_NEON?: string;
  REPOSITORY_OWNER?: string;
  USAGE_KEY_GITHUB?: string;

  /** Only on a developer's computer: the address of dev/local.ts, which plays database, storage and models. */
  LOCAL_URL?: string;
  /** Seconds before a silent model is asked again. A model on a developer's computer needs longer than one at Cloudflare. */
  PATIENCE?: string;
}
