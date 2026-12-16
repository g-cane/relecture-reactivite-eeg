// Mini-frise de position (sous la barre d'outils) : toute la fenêtre de lecture,
// de −40 s à fin + 40 s, la page affichée en surbrillance et le marqueur Stim.
// Un clic centre la page sur l'instant visé. Dessinée dans un canvas : le DOM ne
// porte aucune durée.

export interface EtatFrise {
  minS: number;
  maxS: number;
  dureeStimS: number;
  debutS: number;
  pageS: number;
}

import { MARGES } from "./trace";

const HAUTEUR = 24;
// Alignée sur la zone des traces.
const GAUCHE = MARGES.gauche;
const DROITE = MARGES.droite;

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
    const u = (xPx - GAUCHE) / Math.max(1, largeurPx - GAUCHE - DROITE);
    return e.minS + Math.min(1, Math.max(0, u)) * (e.maxS - e.minS);
  }

  dessiner(e: EtatFrise): void {
    this.#etat = e;
    const largeur = this.racine.clientWidth;
    if (largeur === 0) return;
    const dpr = window.devicePixelRatio || 1;
    this.racine.width = Math.round(largeur * dpr);
    this.racine.height = Math.round(HAUTEUR * dpr);
    const ctx = this.racine.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const l = largeur - GAUCHE - DROITE;
    const x = (t: number) => GAUCHE + ((t - e.minS) / (e.maxS - e.minS)) * l;
    ctx.clearRect(0, 0, largeur, HAUTEUR);
    ctx.fillStyle = "#444";
    ctx.font = "11px system-ui, sans-serif";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    ctx.fillText("Position", GAUCHE - 8, HAUTEUR / 2);
    ctx.fillStyle = "#e9ebef";
    ctx.fillRect(GAUCHE, 7, l, 10);
    if (e.dureeStimS > 0) {
      ctx.fillStyle = "#c9ccd3";
      ctx.fillRect(x(0), 7, x(e.dureeStimS) - x(0), 10);
    }
    ctx.fillStyle = "rgb(31 63 143 / 28%)";
    ctx.strokeStyle = "#1f3f8f";
    ctx.lineWidth = 1.5;
    const xp = x(e.debutS);
    const lp = x(e.debutS + e.pageS) - xp;
    ctx.fillRect(xp, 3, lp, 18);
    ctx.strokeRect(xp, 3, lp, 18);
    ctx.beginPath();
    ctx.moveTo(x(0), 1);
    ctx.lineTo(x(0), HAUTEUR - 1);
    ctx.stroke();
  }
}
