// Tests en vrais navigateurs (§ 9) : Chromium, Firefox et WebKit dans la CI.
// Le serveur de développement Vite sert la page de test (hors du build).
import { defineConfig, devices } from "@playwright/test";

const PORT = 5179;

export default defineConfig({
  testDir: "tests/navigateur",
  testMatch: "**/*.spec.ts",
  globalSetup: "./tests/navigateur/configuration.ts",
  timeout: 60_000,
  forbidOnly: !!process.env.CI,
  reporter: process.env.CI ? "list" : "line",
  use: { baseURL: `http://127.0.0.1:${PORT}`, trace: "off" },
  webServer: {
    command: `npx vite --port ${PORT} --strictPort --host 127.0.0.1`,
    url: `http://127.0.0.1:${PORT}/tests/navigateur/page_interop.html`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
  ],
});
