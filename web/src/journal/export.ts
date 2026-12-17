// Export cumulatif (§ 6.7) et vérification d'une sauvegarde à importer. Mêmes
// contrôles que suivi/chaine.py (verifier_export).
import type { ReponseEnregistree } from "../session/session";
import { canonique } from "./canonique";
import { type Entree, tete, verifierChaine } from "./chaine";
import { rejouer } from "./rejeu";

export const FORMAT_EXPORT = "relecture-export-1";

export interface Export {
  format: string;
  version_app: string;
  commit_app: string;
  exporte_le: string;
  id_paquet: string;
  lecteur: string;
  phase: number;
  sha256_paquet: string;
  profil: unknown;
  calibration: unknown;
  reponses: ReponseEnregistree[];
  n_entrees: number;
  empreinte_tete: string;
  journal: Entree[];
}

const deux = (n: number) => String(n).padStart(2, "0");

/** export_<code>_phase<x>_bloc<yy>_<AAAAMMJJ-HHMM>.json (heure locale). */
export function nomExport(lecteur: string, phase: number, bloc: number, d: Date): string {
  const date =
    `${d.getFullYear()}${deux(d.getMonth() + 1)}${deux(d.getDate())}` +
    `-${deux(d.getHours())}${deux(d.getMinutes())}`;
  return `export_${lecteur}_phase${phase}_bloc${deux(bloc)}_${date}.json`;
}

export function construireExport(o: Omit<Export, "format" | "n_entrees" | "empreinte_tete">): Export {
  return {
    format: FORMAT_EXPORT,
    ...o,
    n_entrees: o.journal.length,
    empreinte_tete: tete(o.journal),
  };
}

function memesReponses(a: readonly ReponseEnregistree[], b: readonly ReponseEnregistree[]): boolean {
  const tri = (x: readonly ReponseEnregistree[]) => [...x].sort((p, q) => p.rang - q.rang);
  try {
    return canonique(tri(a)) === canonique(tri(b));
  } catch {
    return false;
  }
}

/** Erreurs d'un export (liste vide s'il est intègre). */
export function verifierExport(x: unknown): string[] {
  const e = x as Partial<Export> | null;
  if (!e || typeof e !== "object" || e.format !== FORMAT_EXPORT) return ["format inconnu"];
  if (!Array.isArray(e.journal)) return ["journal absent"];
  const erreurs = verifierChaine(e.journal);
  if (e.n_entrees !== e.journal.length) erreurs.push("n_entrees ne correspond pas au journal");
  if (e.empreinte_tete !== tete(e.journal)) erreurs.push("empreinte de tête incorrecte");
  if (erreurs.length) return erreurs;
  for (const o of e.journal.filter((x) => x.type === "ouverture")) {
    if (o.details.lecteur !== e.lecteur) erreurs.push("lecteur de l'export différent de celui du journal");
    if (o.details.id_paquet !== e.id_paquet) {
      erreurs.push("id_paquet de l'export différent de celui du journal");
    }
  }
  const empreintes = new Set(
    e.journal.filter((x) => x.type === "empreinte_paquet").map((x) => x.details.sha256_paquet),
  );
  if (empreintes.size && (empreintes.size > 1 || !empreintes.has(e.sha256_paquet))) {
    erreurs.push("sha256_paquet de l'export différent de celui du journal");
  }
  if (!Array.isArray(e.reponses) || !memesReponses(rejouer(e.journal), e.reponses)) {
    erreurs.push("les réponses ne correspondent pas au rejeu du journal");
  } else if (e.reponses.some((r) => r.sha256_paquet !== e.sha256_paquet)) {
    erreurs.push("sha256_paquet d'une réponse différent de celui de l'export");
  }
  return [...new Set(erreurs)];
}

/** Vrai si `local` est un préfixe de `importe` (mêmes empreintes, dans l'ordre). */
export function estPrefixe(local: readonly Entree[], importe: readonly Entree[]): boolean {
  return local.length <= importe.length && local.every((x, i) => x.empreinte === importe[i]?.empreinte);
}

/** Propose le fichier au téléchargement (Blob + lien `download`, sans réseau). */
export function telecharger(nom: string, contenu: unknown): void {
  const blob = new Blob([JSON.stringify(contenu, null, 1)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = nom;
  a.hidden = true;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
