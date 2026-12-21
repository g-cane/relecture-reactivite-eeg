// Calibration de l'écran (§ 6.1) : ajuster le rectangle à la largeur d'une carte bancaire.
import { el, nombreFr } from "../dom";
import {
  type Calibration,
  calibrer,
  LARGEUR_CARTE_MAX_PX,
  LARGEUR_CARTE_MIN_PX,
  PX_PAR_MM_NOMINAL,
  LARGEUR_CARTE_MM,
} from "../signal/calibration";

/**
 * Largeur de départ du rectangle (px CSS) : celle de la calibration précédente, ramenée
 * au zoom actuel (les px CSS par mm varient comme 1 / devicePixelRatio), sinon la
 * valeur nominale.
 */
export function largeurDepart(precedente: Calibration | null, devicePixelRatio: number): number {
  const brute = precedente
    ? (precedente.largeurCartePx * precedente.devicePixelRatio) / devicePixelRatio
    : LARGEUR_CARTE_MM * PX_PAR_MM_NOMINAL;
  return Math.min(LARGEUR_CARTE_MAX_PX, Math.max(LARGEUR_CARTE_MIN_PX, Math.round(brute * 2) / 2));
}

export function ecranCalibration(
  precedente: Calibration | null,
  surValide: (c: Calibration) => void,
  motif?: string,
): HTMLElement {
  let largeur = largeurDepart(precedente, window.devicePixelRatio || 1);
  const carte = el("div", { class: "carte", "aria-label": "Rectangle à ajuster" });
  const curseur = el("input", {
    type: "range",
    min: LARGEUR_CARTE_MIN_PX,
    max: LARGEUR_CARTE_MAX_PX,
    step: 0.5,
    "aria-label": "Largeur du rectangle",
  });
  const valeur = el("span", { class: "valeur" });
  const maj = () => {
    carte.style.width = `${largeur}px`;
    carte.style.height = `${(largeur * 53.98) / LARGEUR_CARTE_MM}px`;
    curseur.value = String(largeur);
    valeur.textContent = `${nombreFr(largeur / LARGEUR_CARTE_MM, 2)} px/mm`;
  };
  const pas = (d: number) => {
    largeur = Math.min(LARGEUR_CARTE_MAX_PX, Math.max(LARGEUR_CARTE_MIN_PX, largeur + d));
    maj();
  };
  curseur.addEventListener("input", () => {
    largeur = Number(curseur.value);
    maj();
  });
  const moins = el("button", { type: "button" }, "−");
  const plus = el("button", { type: "button" }, "+");
  moins.addEventListener("click", () => pas(-0.5));
  plus.addEventListener("click", () => pas(0.5));
  const valider = el("button", { type: "button", class: "valider" }, "Valider la calibration");
  valider.addEventListener("click", () =>
    surValide(calibrer(largeur, window.devicePixelRatio || 1, new Date())),
  );
  const racine = el(
    "section",
    { class: "calibration" },
    el("h1", {}, "Calibration de l'écran"),
    ...(motif ? [el("p", { class: "motif-calibration", role: "alert" }, motif)] : []),
    el(
      "p",
      {},
      "Le zoom du navigateur est libre, mais l'outil fait refaire la calibration à chaque " +
        "changement de zoom. Posez une carte bancaire contre l'écran, puis ajustez le " +
        "rectangle pour qu'il ait exactement sa largeur (85,60 mm).",
    ),
    carte,
    el("div", { class: "reglage" }, moins, curseur, plus, valeur),
    valider,
  );
  maj();
  return racine;
}
