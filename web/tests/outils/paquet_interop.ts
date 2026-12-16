// Génère, par Python, un paquet .relec synthétique dans un dossier temporaire
// (jamais dans le dépôt) : outils/generer_paquet_interop.py.
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const RACINE = resolve(fileURLToPath(new URL(".", import.meta.url)), "../../..");

export interface VeriteInterop {
  mot_de_passe: string;
  sha256_paquet: string;
  lecteur: string;
  phase: number;
  plan: unknown[];
  n_blocs_chiffres: number;
  taille_bloc_chiffre: number;
  segments: Record<
    string,
    {
      sha256: string;
      ecg_present: boolean;
      echelles_uV: number[];
      i_t0: number;
      duree_stim_s: number;
      n_utile: number;
      n_total: number;
    }
  >;
}

function python(): string {
  const candidats = [
    process.env.PYTHON,
    join(RACINE, ".venv", "bin", "python"),
    join(RACINE, ".venv", "Scripts", "python.exe"),
  ];
  for (const c of candidats) if (c && (c === process.env.PYTHON || existsSync(c))) return c;
  return process.platform === "win32" ? "python" : "python3";
}

/** Lance un script Python du dépôt avec un dossier temporaire neuf (hors du dépôt). */
export function lancerPython(script: string, prefixe: string, ...args: string[]): string {
  const dossier = mkdtempSync(join(tmpdir(), prefixe));
  const r = spawnSync(python(), [join(RACINE, "outils", script), dossier, ...args], {
    cwd: RACINE,
    encoding: "utf-8",
  });
  if (r.status !== 0) {
    throw new Error(
      `${script} a échoué (Python et requirements.txt sont nécessaires ; variable PYTHON ` +
        `pour choisir l'interpréteur) : ${r.stderr ?? r.error}`,
    );
  }
  return dossier;
}

/** Lance un module Python du dépôt (chemin relatif à la racine) ; renvoie code et sorties. */
export function executerPython(
  script: string,
  ...args: string[]
): { status: number | null; stdout: string; stderr: string } {
  const cible = script.startsWith("-") ? script : join(RACINE, script);
  const r = spawnSync(python(), [cible, ...args], { cwd: RACINE, encoding: "utf-8" });
  return { status: r.status, stdout: r.stdout ?? "", stderr: r.stderr ?? String(r.error ?? "") };
}

export function genererPaquetInterop(): string {
  return lancerPython("generer_paquet_interop.py", "relec-interop-");
}

export function lireVerite(dossier: string): VeriteInterop {
  return JSON.parse(readFileSync(join(dossier, "verite_interop.json"), "utf-8")) as VeriteInterop;
}

export const NOM_PAQUET = "paquet_interop.relec";
