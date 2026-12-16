import { execSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { defineConfig } from "vitest/config";

const pkg = JSON.parse(readFileSync(new URL("./package.json", import.meta.url), "utf-8")) as {
  version: string;
};

/** Commit du code construit (consigné dans le journal et l'export). */
function commitApp(): string {
  const sha = process.env.GITHUB_SHA;
  if (sha && /^[0-9a-f]{40}$/.test(sha)) return sha;
  try {
    return execSync("git rev-parse HEAD", { encoding: "utf-8", stdio: ["ignore", "pipe", "ignore"] }).trim();
  } catch {
    return "inconnu";
  }
}

export default defineConfig({
  // Chemins relatifs : le même build sert sous /vX.Y/ et en archive locale (§ 10).
  base: "./",
  define: {
    __VERSION_APP__: JSON.stringify(pkg.version),
    __COMMIT_APP__: JSON.stringify(commitApp()),
  },
  worker: { format: "es" },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    sourcemap: false,
    modulePreload: { polyfill: false },
    assetsInlineLimit: 0,
  },
  test: {
    include: ["tests/**/*.test.ts"],
    environment: "node",
    globalSetup: ["tests/configuration_globale.ts"],
    testTimeout: 30_000,
  },
});
