// Avertissement non bloquant si la fenêtre fait moins de 1280 px de large (§ 10).
import { el } from "../dom";

export const LARGEUR_MIN_PX = 1280;

/**
 * Affiche ou masque le bandeau selon la largeur de la fenêtre ; `rappel` est appelé
 * à chaque passage sous le seuil ou au-dessus (pour le journal). Renvoie l'arrêt.
 */
export function surveillerLargeur(rappel?: (largeur: number, etroite: boolean) => void): () => void {
  const bandeau = el(
    "div",
    { class: "bandeau-avertissement", role: "status", hidden: true },
    `La fenêtre fait moins de ${LARGEUR_MIN_PX} px de large : agrandissez-la ` +
      "(ou passez en plein écran) pour une lecture confortable.",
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
  return () => {
    window.removeEventListener("resize", verifier);
    bandeau.remove();
  };
}
