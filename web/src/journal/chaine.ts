// Journal en ajout seul, chaîné par SHA-256 (§ 6.7). Chaque entrée porte l'empreinte
// de la précédente ; son empreinte est le SHA-256 (hexadécimal) du JSON canonique de
// l'entrée privée du champ « empreinte ». Mêmes règles dans suivi/chaine.py.
import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex } from "@noble/hashes/utils.js";
import { octetsCanoniques } from "./canonique";

export const EMPREINTE_ORIGINE = "0".repeat(64);

export type TypeEntree =
  | "ouverture"
  | "empreinte_paquet"
  | "stockage"
  | "version_differente"
  | "calibration"
  | "fenetre_etroite"
  | "bandeau_largeur"
  | "zoom_modifie"
  | "affichage"
  | "navigation"
  | "longueur_page"
  | "sensibilite"
  | "sensibilite_ecg"
  | "filtres"
  | "validation"
  | "reouverture"
  | "pause"
  | "reprise"
  | "fin_bloc"
  | "export"
  | "import"
  | "quitter"
  | "profil"
  | "consignes"
  | "verrouillage"
  | "deverrouillage"
  | "deverrouillage_refuse";

export interface Entree {
  n: number;
  session: string;
  horodatage_ms: number;
  t_mono_ms: number;
  type: TypeEntree;
  details: Record<string, unknown>;
  empreinte_precedente: string;
  empreinte: string;
}

export type EntreeSansEmpreinte = Omit<Entree, "empreinte">;

export function empreinte(e: EntreeSansEmpreinte): string {
  const { n, session, horodatage_ms, t_mono_ms, type, details, empreinte_precedente } = e;
  return bytesToHex(
    sha256(octetsCanoniques({ n, session, horodatage_ms, t_mono_ms, type, details, empreinte_precedente })),
  );
}

export function sceller(e: EntreeSansEmpreinte): Entree {
  return { ...e, empreinte: empreinte(e) };
}

/** Erreurs de la chaîne (vide si elle est intègre). */
export function verifierChaine(entrees: readonly Entree[]): string[] {
  const erreurs: string[] = [];
  let precedente = EMPREINTE_ORIGINE;
  entrees.forEach((e, i) => {
    if (e.n !== i) erreurs.push(`entrée ${i} : numéro ${e.n} au lieu de ${i}`);
    if (e.empreinte_precedente !== precedente) erreurs.push(`entrée ${i} : chaînage rompu`);
    let attendue = "";
    try {
      attendue = empreinte(e);
    } catch {
      erreurs.push(`entrée ${i} : contenu non canonique`);
    }
    if (attendue !== e.empreinte) erreurs.push(`entrée ${i} : empreinte incorrecte`);
    precedente = e.empreinte;
  });
  if (entrees.length > 0 && entrees[0]?.type !== "ouverture") {
    erreurs.push("la chaîne ne commence pas par une entrée d'ouverture");
  }
  return erreurs;
}

/** Empreinte de tête : celle de la dernière entrée (ou l'origine si le journal est vide). */
export function tete(entrees: readonly Entree[]): string {
  return entrees.at(-1)?.empreinte ?? EMPREINTE_ORIGINE;
}

export function nouvelleSession(): string {
  const o = new Uint8Array(8);
  crypto.getRandomValues(o);
  return bytesToHex(o);
}
