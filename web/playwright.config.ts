// Tests en vrais navigateurs (§ 9) : Chromium, Firefox et WebKit dans la CI.
// Le serveur de développement Vite sert la page de test (hors du build).
import { defineConfig, devices } from "@playwright/test";

const PORT = 5180;
const PORT_DEV = 5179;
const SORTIE = "node_modules/.cache/site-tests";

export default defineConfig({
  testDir: "tests/navigateur",
  testMatch: "**/*.spec.ts",
  globalSetup: "./tests/navigateur/configuration.ts",
  timeout: 60_000,
  forbidOnly: !!process.env.CI,
  reporter: process.env.CI ? "list" : "line",
  use: { baseURL: `http://127.0.0.1:${PORT}`, trace: "off", screenshot: "only-on-failure" },
  webServer: [
    {
      // Page de test d'interopérabilité (hors du build) : serveur de développement.
      command: `npx vite --port ${PORT_DEV} --strictPort --host 127.0.0.1`,
      url: `http://127.0.0.1:${PORT_DEV}/tests/navigateur/page_interop.html`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      // L'application elle-même : le site construit, tel qu'il sera publié (CSP comprise).
      command: `npx vite build --outDir ${SORTIE} && npx vite preview --outDir ${SORTIE} --port ${PORT} --strictPort --host 127.0.0.1`,
      url: `http://127.0.0.1:${PORT}/`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
  ],
});
