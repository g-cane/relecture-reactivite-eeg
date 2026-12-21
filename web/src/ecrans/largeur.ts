// Avertissement non bloquant quand la zone de tracé est physiquement étroite (§ 6.1) :
// largeur du tracé en mm = largeur en px CSS / px par mm de la calibration, comparée à
// `largeur_trace_min_mm` (config_lecture.yaml). Le seuil ne dépend ni de la mise à
// l'échelle du système ni du zoom. Le bandeau se ferme par « J'ai compris » et revient
// à la session suivante.
import { el, nombreFr } from "../dom";

/** Seuil par défaut, pour un paquet dont la configuration ne le donne pas. */
export const LARGEUR_TRACE_MIN_MM_DEFAUT = 300;

/** Tracé affiché : largeur (px CSS), calibration (px/mm), page (s) et base de temps (mm/s). */
export interface MesureTrace {
  largeurPx: number;
  pxParMm: number;
  pageS: number;
  mmParS: number;
}

export function largeurTraceMm(m: Pick<MesureTrace, "largeurPx" | "pxParMm">): number {
  return m.largeurPx / m.pxParMm;
}

export function texteBandeauLargeur(m: MesureTrace): string {
  return (
    `Zone de tracé étroite (${nombreFr(largeurTraceMm(m) / 10, 1)} cm) : en page de ${m.pageS} s, ` +
    `la base de temps est de ${nombreFr(m.mmParS, 1)} mm/s. Si possible, utilisez un écran ` +
    "plus grand (22 pouces ou plus). Sinon, agrandissez la fenêtre au maximum. Vous pouvez " +
    "aussi réduire le zoom du navigateur (Ctrl et −) pour gagner un peu de place : l'outil " +
    "vous fera alors refaire la calibration."
  );
}

/** Apparition, disparition (tracé assez large, ou hors de la lecture), fermeture. */
export type EvenementBandeau = "affiche" | "masque" | "ferme";

export interface BandeauLargeur {
  readonly racine: HTMLElement;
  /** Tracé affiché, ou null hors de l'écran de lecture (bandeau masqué). */
  maj(m: MesureTrace | null): void;
  /** Seuil du paquet ouvert (mm). */
  fixerSeuil(mm: number): void;
  /** Nouvelle session : un bandeau fermé pourra revenir. */
  reinitialiser(): void;
}

/** Bandeau de largeur ; `rappel` reçoit chaque événement avec la mesure en cours. */
export function bandeauLargeur(rappel?: (e: EvenementBandeau, m: MesureTrace | null) => void): BandeauLargeur {
  const texte = el("span", { class: "texte-bandeau-largeur" });
  const bouton = el("button", { type: "button", class: "fermer-bandeau" }, "J'ai compris");
  const racine = el(
    "div",
    { class: "bandeau-avertissement bandeau-largeur", role: "status", hidden: true },
    texte,
    bouton,
  );
  let seuil = LARGEUR_TRACE_MIN_MM_DEFAUT;
  let ferme = false;
  let visible = false;
  let derniere: MesureTrace | null = null;
  bouton.addEventListener("click", () => {
    ferme = true;
    racine.hidden = true;
    visible = false;
    rappel?.("ferme", derniere);
  });
  return {
    racine,
    fixerSeuil(mm) {
      seuil = Number.isFinite(mm) && mm > 0 ? mm : LARGEUR_TRACE_MIN_MM_DEFAUT;
    },
    reinitialiser() {
      ferme = false;
    },
    maj(m) {
      derniere = m;
      const etroite = m !== null && largeurTraceMm(m) < seuil;
      if (etroite) {
        const t = texteBandeauLargeur(m);
        if (texte.textContent !== t) texte.textContent = t;
      }
      if (ferme) return;
      racine.hidden = !etroite;
      if (etroite !== visible) {
        visible = etroite;
        rappel?.(etroite ? "affiche" : "masque", m);
      }
    },
  };
}
