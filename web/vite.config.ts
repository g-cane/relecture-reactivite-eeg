import { execSync, spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

const RACINE = resolve(fileURLToPath(new URL(".", import.meta.url)), "..");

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

function python(): string {
  if (process.env.PYTHON) return process.env.PYTHON;
  for (const c of [join(RACINE, ".venv", "bin", "python"), join(RACINE, ".venv", "Scripts", "python.exe")]) {
    if (existsSync(c)) return c;
  }
  return process.platform === "win32" ? "python" : "python3";
}

/**
 * Paquet de démonstration (§ 6.1) : entièrement synthétique, produit à chaque build
 * par outils/generer_paquet_demo.py dans un dossier temporaire, et publié avec le
 * site. Il n'est jamais écrit dans le dépôt.
 */
function paquetDemo(): Plugin {
  let octets: Buffer | null = null;
  const produire = (): Buffer => {
    if (octets) return octets;
    const dossier = mkdtempSync(join(tmpdir(), "relec-demo-site-"));
    try {
      const r = spawnSync(python(), [join(RACINE, "outils", "generer_paquet_demo.py"), dossier], {
        cwd: RACINE,
        encoding: "utf-8",
      });
      if (r.status !== 0) {
        throw new Error(`generer_paquet_demo.py a échoué (Python et requirements.txt sont nécessaires) : ${r.stderr}`);
      }
      octets = readFileSync(join(dossier, "paquet_demo.relec"));
      return octets;
    } finally {
      rmSync(dossier, { recursive: true, force: true });
    }
  };
  return {
    name: "paquet-demo",
    generateBundle() {
      this.emitFile({ type: "asset", fileName: "paquet_demo.relec", source: produire() });
    },
    configureServer(serveur) {
      serveur.middlewares.use("/paquet_demo.relec", (_requete, reponse) => {
        reponse.setHeader("Content-Type", "application/octet-stream");
        reponse.end(produire());
      });
    },
  };
}

export default defineConfig({
  plugins: [paquetDemo()],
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
