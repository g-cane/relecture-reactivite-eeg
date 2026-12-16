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

export function genererPaquetInterop(): string {
  const dossier = mkdtempSync(join(tmpdir(), "relec-interop-"));
  const r = spawnSync(python(), [join(RACINE, "outils", "generer_paquet_interop.py"), dossier], {
    cwd: RACINE,
    encoding: "utf-8",
  });
  if (r.status !== 0) {
    throw new Error(
      "Génération du paquet d'interopérabilité impossible (Python et requirements.txt " +
        `sont nécessaires ; variable PYTHON pour choisir l'interpréteur) : ${r.stderr ?? r.error}`,
    );
  }
  return dossier;
}

export function lireVerite(dossier: string): VeriteInterop {
  return JSON.parse(readFileSync(join(dossier, "verite_interop.json"), "utf-8")) as VeriteInterop;
}

export const NOM_PAQUET = "paquet_interop.relec";
