// Le site construit (§ 6.8) : CSP en <meta>, aucune ressource externe, aucune trace
// des pages de test, pas de carte de sources.
import { mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "vite";
import { afterAll, beforeAll, describe, expect, it } from "vitest";

const CSP =
  "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; " +
  "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'";

const WEB = fileURLToPath(new URL("..", import.meta.url));
let sortie = "";

function fichiers(dossier: string): string[] {
  return readdirSync(dossier).flatMap((n) => {
    const c = join(dossier, n);
    return statSync(c).isDirectory() ? fichiers(c) : [c];
  });
}

beforeAll(async () => {
  sortie = mkdtempSync(join(tmpdir(), "relec-build-"));
  await build({
    root: WEB,
    configFile: join(WEB, "vite.config.ts"),
    logLevel: "silent",
    build: { outDir: sortie, emptyOutDir: true },
  });
}, 60_000);

afterAll(() => rmSync(sortie, { recursive: true, force: true }));

describe("build", () => {
  it("index.html pose exactement la CSP du § 6.8, en <meta>", () => {
    const html = readFileSync(join(sortie, "index.html"), "utf-8");
    const m = html.match(/<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]+)"/);
    expect(m?.[1]).toBe(CSP);
  });

  it("ne référence aucune ressource externe ni service worker", () => {
    for (const f of fichiers(sortie)) {
      const t = readFileSync(f, "utf-8");
      expect(t, relative(sortie, f)).not.toMatch(/(?:src|href)\s*=\s*["'](?:https?:)?\/\//);
      expect(t, relative(sortie, f)).not.toMatch(/@import\s+url\(\s*["']?(?:https?:)?\/\//);
      expect(t, relative(sortie, f)).not.toMatch(/serviceWorker\s*\.\s*register/);
    }
  });

  it("embarque le worker du SHA-256 et le commit du code construit", () => {
    const noms = fichiers(sortie).map((f) => relative(sortie, f));
    expect(noms.some((n) => /^assets\/sha256\.worker-[\w-]+\.js$/.test(n))).toBe(true);
    const js = fichiers(sortie)
      .filter((f) => f.endsWith(".js"))
      .map((f) => readFileSync(f, "utf-8"))
      .join("\n");
    expect(js).toMatch(/["`](?:[0-9a-f]{40}|inconnu)["`]/);
  });

  it("publie le paquet de démonstration, produit au build (jamais dans le dépôt)", () => {
    const f = join(sortie, "paquet_demo.relec");
    expect(statSync(f).size).toBeGreaterThan(100_000);
    expect(readFileSync(f).subarray(0, 6).toString("latin1")).toBe("RELEC1");
  });

  it("ne contient ni page de test ni carte de sources", () => {
    const noms = fichiers(sortie).map((f) => relative(sortie, f));
    expect(noms.some((n) => n.includes("navigateur") || n.endsWith(".map"))).toBe(false);
    for (const f of fichiers(sortie)) {
      expect(readFileSync(f, "utf-8")).not.toMatch(/page_interop|window\.interop/);
    }
  });
});
