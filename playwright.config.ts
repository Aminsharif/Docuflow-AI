import { defineConfig, devices } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";

function readDotEnv(path: string): Record<string, string> {
  if (!existsSync(path)) {
    return {};
  }
  const values: Record<string, string> = {};
  for (const rawLine of readFileSync(path, "utf-8").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) {
      continue;
    }
    const index = line.indexOf("=");
    const key = line.slice(0, index).trim();
    let value = line.slice(index + 1).trim();
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1);
    }
    values[key] = value;
  }
  return values;
}

const fileEnv = readDotEnv(".env");
const processEnv = Object.fromEntries(
  Object.entries(process.env).filter((entry): entry is [string, string] => {
    return typeof entry[1] === "string";
  }),
);
const mergedEnv = { ...fileEnv, ...processEnv };

const databaseUrl =
  process.env.E2E_DATABASE_URL ??
  fileEnv.TEST_DATABASE_URL ??
  fileEnv.DATABASE_URL ??
  process.env.TEST_DATABASE_URL ??
  process.env.DATABASE_URL;

if (!databaseUrl) {
  throw new Error(
    "Playwright E2E requires DATABASE_URL or TEST_DATABASE_URL (or E2E_DATABASE_URL).",
  );
}

const integrationKey =
  process.env.E2E_INTEGRATION_KEY ??
  Buffer.alloc(32, "e").toString("base64url");

const apiEnv: Record<string, string> = {
  ...mergedEnv,
  APP_ENV: "test",
  COOKIE_SECURE: "false",
  LOG_LEVEL: "WARNING",
  RATE_LIMIT_ENABLED: "false",
  DEMO_MODE: "true",
  DEMO_SESSION_TTL_MINUTES: "1",
  DATABASE_URL: databaseUrl,
  TEST_DATABASE_URL: databaseUrl,
  INTEGRATION_ENCRYPTION_KEY: integrationKey,
  OPENAI_API_KEY: "e2e-stub",
  OPENAI_MODEL: "e2e-stub",
  OPENAI_BASE_URL: "http://127.0.0.1:9100/v1",
  EMAIL_PROVIDER: "console",
  E2E_API_PORT: "8100",
  E2E_MOCK_PORT: "9100",
};

const webEnv: Record<string, string> = {
  ...mergedEnv,
  API_ORIGIN: "http://127.0.0.1:8100",
  NEXT_PUBLIC_API_BASE_URL: "/api/v1",
  NEXT_PUBLIC_CSRF_COOKIE_NAME: "docuflow_csrf",
};

export default defineConfig({
  testDir: "./e2e",
  outputDir: "test-results",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 120_000,
  expect: {
    timeout: 15_000,
  },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://127.0.0.1:3100",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: [
    {
      command:
        "uv run alembic upgrade head && uv run python -m scripts.e2e_server",
      cwd: "apps/api",
      url: "http://127.0.0.1:8100/api/v1/health",
      env: apiEnv,
      timeout: 180_000,
      reuseExistingServer: false,
    },
    {
      command: "uv run python -m scripts.mock_openai_e2e",
      cwd: "apps/api",
      url: "http://127.0.0.1:9100/health",
      env: apiEnv,
      timeout: 60_000,
      reuseExistingServer: false,
    },
    {
      command: "npm run build && npm run start -- -p 3100",
      cwd: "apps/web",
      url: "http://127.0.0.1:3100/login",
      env: webEnv,
      timeout: 240_000,
      reuseExistingServer: false,
    },
  ],
});
