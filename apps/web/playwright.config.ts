import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "e2e",
  use: {
    baseURL: "http://127.0.0.1:8000",
    channel: "chrome",
    viewport: { width: 1366, height: 850 },
  },
});
