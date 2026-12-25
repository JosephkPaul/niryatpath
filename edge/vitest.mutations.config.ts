/** Only the quick tests that need no Worker and no database, because Stryker runs them once for every change that it makes. */

import { defineConfig } from "vitest/config";

export default defineConfig({
  test: { include: ["tests/{check,guard,numbers,properties}.test.ts"] },
});
