import path from "node:path";

import { config as loadEnv } from "dotenv";
import { defineConfig } from "vitest/config";

// apps/api's environment, the way its own vitest config loads it: apps/api/.env, then the
// Floci-generated apps/api/.env.floci (the AWS emulator's DATABASE_URL and resource ids)
// overriding it. Variables already set, as in CI, are not overridden by .env.
const apiDir = path.resolve(__dirname, "../apps/api");
loadEnv({ path: path.join(apiDir, ".env"), quiet: true });
loadEnv({ path: path.join(apiDir, ".env.floci"), override: true, quiet: true });

export default defineConfig({
  resolve: {
    // apps/web's own path alias, so its route handlers import as they do under Next.
    alias: { "@": path.resolve(__dirname, "../apps/web") },
  },
  test: {
    root: path.resolve(__dirname, ".."),
    environment: "node",
    include: ["e2e/**/*.e2e.test.ts"],
    // One stack per file, sharing apps/api's local database with its own tests.
    fileParallelism: false,
    testTimeout: 60_000,
    hookTimeout: 90_000,
  },
});
