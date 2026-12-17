// Mini-frise de position (sous la barre d'outils) : toute la fenêtre de lecture,
// de −40 s (à gauche) à +40 s (à droite) autour du début de la stimulation, avec un
// repère toutes les 10 s, la page affichée en surbrillance et le marqueur Stim.
// Un clic ouvre la page qui contient l'instant visé (centrée sur lui, puis bornée).
// Dessinée dans un canvas : le DOM ne porte aucune durée.

export interface EtatFrise {
  minS: number;
  maxS: number;
  debutS: number;
  pageS: number;
}

import { abscisseFrise, reperesFrise, tempsFrise } from "./geometrie";
import { MARGES } from "./trace";

/** Hauteur (px CSS) : piste et barre en haut, libellés des repères en dessous. */
export const HAUTEUR_FRISE = 38;
// Alignée sur la zone des traces.
const GAUCHE = MARGES.gauche;
const DROITE = MARGES.droite;
const BLEU = "#1f3f8f";

export class Frise {
  readonly racine: HTMLCanvasElement;
  #etat: EtatFrise | null = null;

  constructor(surClic: (tS: number) => void) {
    this.racine = document.createElement("canvas");
    this.racine.className = "frise";
    this.racine.setAttribute("aria-label", "Position de la page dans l'extrait ; cliquer pour s'y rendre");
    this.racine.addEventListener("click", (e) => {
      const r = this.racine.getBoundingClientRect();
      const t = this.temps(e.clientX - r.left, r.width);
      if (t !== null) surClic(t);
    });
  }

  /** Instant (s) correspondant à une abscisse (px CSS), ou null hors frise. */
  temps(xPx: number, largeurPx: number): number | null {
    const e = this.#etat;
    if (!e) return null;
    return tempsFrise(xPx, e.minS, e.maxS, GAUCHE, largeurPx - GAUCHE - DROITE);
  }

  dessiner(e: EtatFrise): void {
    this.#etat = e;
    const largeur = this.racine.clientWidth;
    if (largeur === 0) return;
    const dpr = window.devicePixelRatio || 1;
    this.racine.width = Math.round(largeur * dpr);
    this.racine.height = Math.round(HAUTEUR_FRISE * dpr);
    const ctx = this.racine.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const l = largeur - GAUCHE - DROITE;
    const x = (t: number) => abscisseFrise(t, e.minS, e.maxS, GAUCHE, l);
    const reperes = reperesFrise(e.minS, e.maxS);
    ctx.clearRect(0, 0, largeur, HAUTEUR_FRISE);
    ctx.fillStyle = "#444";
    ctx.font = "11px system-ui, sans-serif";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    ctx.fillText("Position", GAUCHE - 8, 10);
    // Piste, puis repères toutes les 10 s (visibles à travers la barre).
    ctx.fillStyle = "#e9ebef";
    ctx.fillRect(GAUCHE, 5, l, 10);
    ctx.strokeStyle = "#8a93a6";
    ctx.lineWidth = 1;
    for (const r of reperes) {
      if (r.t === 0) continue;
      ctx.beginPath();
      ctx.moveTo(x(r.t), 3);
      ctx.lineTo(x(r.t), 19);
      ctx.stroke();
    }
    // Page affichée.
    ctx.fillStyle = "rgb(31 63 143 / 28%)";
    ctx.strokeStyle = BLEU;
    ctx.lineWidth = 1.5;
    const xp = x(e.debutS);
    const lp = x(e.debutS + e.pageS) - xp;
    ctx.fillRect(xp, 2, lp, 16);
    ctx.strokeRect(xp, 2, lp, 16);
    // Marqueur Stim (t = 0).
    ctx.beginPath();
    ctx.moveTo(x(0), 0);
    ctx.lineTo(x(0), 21);
    ctx.stroke();
    // Libellés sous la piste ; ceux des extrémités restent dans la frise.
    ctx.textBaseline = "top";
    for (const [i, r] of reperes.entries()) {
      ctx.textAlign = i === 0 && r.t === e.minS ? "left" : i === reperes.length - 1 && r.t === e.maxS ? "right" : "center";
      ctx.fillStyle = r.t === 0 ? BLEU : "#444";
      ctx.font = r.t === 0 ? "600 10px system-ui, sans-serif" : "10px system-ui, sans-serif";
      ctx.fillText(r.libelle, x(r.t), 23);
    }
  }
}
