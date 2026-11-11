import { defineConfig } from "@playwright/test";

const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
const url = new URL(baseURL);
if (process.env.QINGJUAN_E2E_DISPOSABLE === "1" && !process.env.QINGJUAN_BACKEND_URL)
  throw new Error("真实E2E必须提供临时服务的 QINGJUAN_BACKEND_URL");

export default defineConfig({
  testDir: "./live-e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  reporter: [["list"]],
  outputDir: "test-results/live",
  use: { baseURL, browserName: "chromium", viewport: { width: 1440, height: 900 }, actionTimeout: 12_000, trace: "off", screenshot: "only-on-failure" },
  webServer: {
    command: `npm run dev -- --port ${url.port || "5180"}`,
    url: `${baseURL}/live/login`,
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
