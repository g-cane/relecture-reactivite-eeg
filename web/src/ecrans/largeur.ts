// Avertissement non bloquant si la fenêtre fait moins de 1600 px de large (§ 6.3) :
// le tracé y est étroit, et la base de temps (mm/s) faible. Le bandeau rappelle la
// base de temps en cours quand un tracé est affiché.
import { el, nombreFr } from "../dom";

export const LARGEUR_MIN_PX = 1600;

export interface SurveillanceLargeur {
  /** Base de temps du tracé affiché (mm/s), ou null s'il n'y en a pas. */
  baseDeTemps(mmParS: number | null): void;
  arreter(): void;
}

export function texteBaseDeTemps(mmParS: number): string {
  return ` Base de temps actuelle : ${nombreFr(mmParS, 1)} mm/s.`;
}

/**
 * Affiche ou masque le bandeau selon la largeur de la fenêtre ; `rappel` est appelé
 * à chaque passage sous le seuil ou au-dessus (pour le journal).
 */
export function surveillerLargeur(rappel?: (largeur: number, etroite: boolean) => void): SurveillanceLargeur {
  const base = el("span", { class: "base-temps-bandeau" });
  const bandeau = el(
    "div",
    { class: "bandeau-avertissement bandeau-largeur", role: "status", hidden: true },
    "Fenêtre étroite : agrandissez-la ou passez en plein écran (F11).",
    base,
  );
  document.body.prepend(bandeau);
  let etat: boolean | null = null;
  const verifier = () => {
    const etroite = window.innerWidth < LARGEUR_MIN_PX;
    bandeau.hidden = !etroite;
    if (etroite !== etat) {
      etat = etroite;
      rappel?.(window.innerWidth, etroite);
    }
  };
  verifier();
  window.addEventListener("resize", verifier);
  return {
    baseDeTemps(mmParS) {
      const texte = mmParS === null || !Number.isFinite(mmParS) ? "" : texteBaseDeTemps(mmParS);
      if (base.textContent !== texte) base.textContent = texte;
    },
    arreter() {
      window.removeEventListener("resize", verifier);
      bandeau.remove();
    },
  };
}
