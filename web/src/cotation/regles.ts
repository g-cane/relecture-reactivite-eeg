// Règles de la cotation (§ 6.4), sans DOM : état, transitions et validation.

export type Reponse = "oui" | "non" | "ininterpretable";
export type TypeReactivite = "acceleration" | "ralentissement" | "sirpids" | "autre";

export const TYPES: readonly TypeReactivite[] = ["acceleration", "ralentissement", "sirpids", "autre"];

export interface EtatCotation {
  reponse: Reponse | null;
  types: ReadonlySet<TypeReactivite>;
  autreTexte: string;
  artefact: boolean;
}

export const LONGUEUR_AUTRE_MAX = 200;

export function etatVide(): EtatCotation {
  return { reponse: null, types: new Set(), autreTexte: "", artefact: false };
}

/** Un seul choix ; « non » et « ininterprétable » effacent les types (grisés). */
export function choisirReponse(e: EtatCotation, r: Reponse): EtatCotation {
  return {
    ...e,
    reponse: r,
    types: r === "oui" ? e.types : new Set(),
    autreTexte: r === "oui" ? e.autreTexte : "",
  };
}

export function typesActifs(e: EtatCotation): boolean {
  return e.reponse === "oui";
}

/** Bascule un type ; sans effet si les types sont grisés. */
export function basculerType(e: EtatCotation, t: TypeReactivite): EtatCotation {
  if (!typesActifs(e)) return e;
  const types = new Set(e.types);
  if (types.has(t)) types.delete(t);
  else types.add(t);
  return { ...e, types, autreTexte: types.has("autre") ? e.autreTexte : "" };
}

export function basculerArtefact(e: EtatCotation): EtatCotation {
  return { ...e, artefact: !e.artefact };
}

export function ecrireAutre(e: EtatCotation, texte: string): EtatCotation {
  return { ...e, autreTexte: texte.slice(0, LONGUEUR_AUTRE_MAX) };
}

/** Message d'erreur si la cotation est incomplète, sinon null. */
export function messageIncomplet(e: EtatCotation): string | null {
  if (e.reponse === null) return "Cotation incomplète : choisissez Oui, Non ou Ininterprétable.";
  if (e.reponse === "oui" && e.types.size === 0) {
    return "Cotation incomplète : si oui, choisissez au moins un type.";
  }
  if (e.types.has("autre") && e.autreTexte.trim() === "") {
    return "Cotation incomplète : décrivez le type « Autre » en quelques mots.";
  }
  return null;
}

/** Raccourcis lus par caractère (KeyboardEvent.key) : identiques en AZERTY et en QWERTY. */
export type Action =
  | { type: "reponse"; reponse: Reponse }
  | { type: "type"; t: TypeReactivite }
  | { type: "artefact" }
  | { type: "valider" }
  | { type: "rouvrir" }
  | { type: "pause" };

export function actionDeTouche(e: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey">):
  | Action
  | null {
  const k = e.key;
  if ((e.ctrlKey || e.metaKey) && !e.altKey && (k === "z" || k === "Z")) return { type: "rouvrir" };
  if (e.ctrlKey || e.metaKey || e.altKey) return null;
  if (k === "Enter") return { type: "valider" };
  if (k === "Escape") return { type: "pause" };
  switch (k.toLowerCase()) {
    case "o":
      return { type: "reponse", reponse: "oui" };
    case "n":
      return { type: "reponse", reponse: "non" };
    case "i":
      return { type: "reponse", reponse: "ininterpretable" };
    case "a":
      return { type: "type", t: "acceleration" };
    case "r":
      return { type: "type", t: "ralentissement" };
    case "s":
      return { type: "type", t: "sirpids" };
    case "x":
      return { type: "type", t: "autre" };
    case "t":
      return { type: "artefact" };
    default:
      return null;
  }
}
