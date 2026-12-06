import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  fullyParallel: false,
  retries: 0,
  use: {
    ...devices["Desktop Chrome"],
    baseURL: process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:5173",
    trace: "on-first-retry",
  },
  webServer: [
    {
      command:
        process.platform === "win32"
          ? ".\\.venv\\Scripts\\python -m uvicorn app.main:app --host 127.0.0.1 --port 8010"
          : "python -m uvicorn app.main:app --host 127.0.0.1 --port 8010",
      cwd: "..",
      url: "http://127.0.0.1:8010/api/v1/health",
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
      env: {
        API_KEY: "nexus-demo-key",
        DEMO_MODE: "true",
        LLM_PROVIDER: "fake",
        RUN_WORKERS_IN_PROCESS: "true",
        DATABASE_URL: process.env.DATABASE_URL || "sqlite:///./nexus-e2e.db",
      },
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5173",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: !process.env.CI,
      env: { VITE_API_PROXY: "http://127.0.0.1:8010" },
      timeout: 120_000,
    },
  ],
});
