import fs from "node:fs";
import { defineConfig } from "@playwright/test";

function resolveChromiumPath(): string | undefined {
  if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE) {
    return process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE;
  }
  for (const candidate of ["/usr/sbin/chromium", "/usr/bin/chromium", "/usr/bin/chromium-browser"]) {
    if (fs.existsSync(candidate)) {
      return candidate;
    }
  }
  return undefined;
}

export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  retries: 0,
  use: {
    baseURL: "http://127.0.0.1:8123",
    headless: true,
    launchOptions: {
      executablePath: resolveChromiumPath(),
      args: [
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
        "--no-sandbox",
      ],
    },
  },
  webServer: {
    command: "../scripts/e2e-server.sh",
    url: "http://127.0.0.1:8123/api/v1/health",
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
