// Rendu Canvas 2D de l'écran de lecture (§ 6.3). Toutes les longueurs sont en
// pixels CSS ; l'échelle physique vient de la calibration (px par mm).
import { abscisse, ordonnee } from "./geometrie";
import type { SignalPrepare } from "./signal";

/** Le sous-ensemble du contexte 2D utilisé (permet un faux contexte dans les tests). */
export type Pinceau = Pick<
  CanvasRenderingContext2D,
  | "save"
  | "restore"
  | "beginPath"
  | "moveTo"
  | "lineTo"
  | "stroke"
  | "rect"
  | "clip"
  | "fillRect"
  | "clearRect"
  | "fillText"
  | "setLineDash"
  | "strokeStyle"
  | "fillStyle"
  | "lineWidth"
  | "font"
  | "textAlign"
  | "textBaseline"
  | "translate"
  | "rotate"
>;

export interface ParametresTrace {
  largeur: number;
  hauteur: number;
  pxParMm: number;
  uvParMmEeg: number;
  uvParMmEcg: number;
  debutS: number;
  pageS: number;
}

export const MARGES = { gauche: 96, droite: 24, haut: 20 } as const;
/** Colonne des noms de groupes (« Longitudinal », « Transverse »), à l'extrême gauche. */
const COLONNE_GROUPE = 20;
/** Bande réservée aux graduations du temps, sous les traces. */
export const AXE = 26;
const NOMS_GROUPES: Record<string, string> = {
  longitudinal_8: "Longitudinal",
  transverse_5: "Transverse",
};

/** Hauteur d'une barre de 50 µV à la sensibilité EEG courante, en px. */
export function hauteurBarre(p: Pick<ParametresTrace, "pxParMm" | "uvParMmEeg">): number {
  return (50 * p.pxParMm) / p.uvParMmEeg;
}

function zoneBarre(p: ParametresTrace): number {
  return hauteurBarre(p) + 22;
}

const COULEURS = {
  fond: "#ffffff",
  grille: "#e3e3e3",
  grilleForte: "#c4c4c4",
  separateur: "#555555",
  trace: "#000000",
  bande: "#ececec",
  marqueur: "#1f3f8f",
  texte: "#222222",
  axe: "#f4f5f7",
  bordAxe: "#9a9a9a",
};
/** Espace d'un séparateur entre groupes de montages, en hauteur de ligne. */
const SEPARATEUR_LIGNES = 0.5;

export interface Ligne {
  libelle: string;
  base: number;
  ecg: boolean;
  valeursUv: Float64Array;
}

export interface Disposition {
  gauche: number;
  largeur: number;
  /** Haut et hauteur de la zone des traces (grille, bande Stim, marqueur). */
  haut: number;
  hauteur: number;
  /** Haut de la bande des graduations du temps. */
  hautAxe: number;
  hauteurLigne: number;
  lignes: Ligne[];
  separateurs: number[];
  groupes: { nom: string; haut: number; bas: number }[];
}

/** Plus grande valeur positive (dessinée vers le bas) d'une trace, en µV. */
function maxPositif(x: Float64Array): number {
  let m = 0;
  for (let i = 0; i < x.length; i++) if ((x[i] as number) > m) m = x[i] as number;
  return m;
}

export function disposer(s: SignalPrepare, p: ParametresTrace): Disposition {
  const gauche = MARGES.gauche;
  const largeur = Math.max(1, p.largeur - MARGES.gauche - MARGES.droite);
  const haut = MARGES.haut;
  const nLignes = s.groupes.reduce((n, g) => n + g.lignes.length, 0);
  const unites = nLignes + SEPARATEUR_LIGNES * Math.max(0, s.groupes.length - 1);
  const disponible = Math.max(1, p.hauteur - haut - AXE - zoneBarre(p));

  // Marge sous la dernière trace : ses déflexions vers le bas (QRS de l'ECG en
  // particulier) n'atteignent pas la bande des graduations. Calculée sur tout le
  // segment, pour que la mise en page ne bouge pas d'une page à l'autre.
  const derniere = s.groupes.at(-1)?.lignes.at(-1);
  const uvParMm = derniere?.derivation.ecg ? p.uvParMmEcg : p.uvParMmEeg;
  const descente = derniere ? (maxPositif(derniere.valeursUv) * p.pxParMm) / uvParMm + 6 : 0;
  let h = disponible / unites;
  for (let k = 0; k < 3; k++) {
    const marge = Math.min(2 * h, Math.max(0, descente - h / 2));
    h = Math.max(1, (disponible - marge) / unites);
  }
  const marge = Math.min(2 * h, Math.max(0, descente - h / 2));

  const lignes: Ligne[] = [];
  const separateurs: number[] = [];
  const groupes: Disposition["groupes"] = [];
  let y = haut;
  s.groupes.forEach((g, i) => {
    if (i > 0) {
      separateurs.push(y + (SEPARATEUR_LIGNES * h) / 2);
      y += SEPARATEUR_LIGNES * h;
    }
    const debut = y;
    for (const l of g.lignes) {
      lignes.push({
        libelle: l.derivation.libelle,
        base: y + h / 2,
        ecg: l.derivation.ecg,
        valeursUv: l.valeursUv,
      });
      y += h;
    }
    groupes.push({ nom: g.nom, haut: debut, bas: y });
  });
  const hauteur = y + marge - haut;
  return {
    gauche,
    largeur,
    haut,
    hauteur,
    hautAxe: haut + hauteur,
    hauteurLigne: h,
    lignes,
    separateurs,
    groupes,
  };
}

/** Points (x, y) d'une trace sur la page, un par échantillon visible (plus un de chaque côté). */
export function pointsTrace(
  l: Ligne,
  s: SignalPrepare,
  d: Disposition,
  p: ParametresTrace,
): { x: Float64Array; y: Float64Array } {
  const uvParMm = l.ecg ? p.uvParMmEcg : p.uvParMmEeg;
  const j0 = Math.max(0, Math.floor(p.debutS * s.fs + s.iT0) - 1);
  const j1 = Math.min(s.nUtile - 1, Math.ceil((p.debutS + p.pageS) * s.fs + s.iT0) + 1);
  const n = Math.max(0, j1 - j0 + 1);
  const x = new Float64Array(n);
  const y = new Float64Array(n);
  for (let k = 0; k < n; k++) {
    const j = j0 + k;
    x[k] = abscisse((j - s.iT0) / s.fs, p.debutS, p.pageS, d.gauche, d.largeur);
    y[k] = ordonnee(l.base, l.valeursUv[j] as number, p.pxParMm, uvParMm);
  }
  return { x, y };
}

function nombre(v: number): string {
  return String(v).replace(".", ",").replace("-", "−");
}

export function dessiner(ctx: Pinceau, s: SignalPrepare, p: ParametresTrace): Disposition {
  const d = disposer(s, p);
  const droite = d.gauche + d.largeur;
  const bas = d.hautAxe;
  const x = (t: number) => abscisse(t, p.debutS, p.pageS, d.gauche, d.largeur);

  ctx.save();
  ctx.fillStyle = COULEURS.fond;
  ctx.fillRect(0, 0, p.largeur, p.hauteur);

  // Zone des traces : rien ne descend dans la bande des graduations.
  ctx.save();
  ctx.beginPath();
  ctx.rect(d.gauche, 0, d.largeur, bas);
  ctx.clip();

  // Bande de stimulation (durée positive seulement).
  if (s.dureeStimS > 0) {
    ctx.fillStyle = COULEURS.bande;
    ctx.fillRect(x(0), d.haut, x(s.dureeStimS) - x(0), d.hauteur);
  }

  // Grille verticale : une ligne par seconde, plus marquée toutes les 5 s.
  ctx.lineWidth = 1;
  for (let t = Math.ceil(p.debutS); t <= p.debutS + p.pageS; t++) {
    ctx.strokeStyle = t % 5 === 0 ? COULEURS.grilleForte : COULEURS.grille;
    ctx.beginPath();
    ctx.moveTo(Math.round(x(t)) + 0.5, d.haut);
    ctx.lineTo(Math.round(x(t)) + 0.5, bas);
    ctx.stroke();
  }

  // Séparateurs entre montages.
  ctx.strokeStyle = COULEURS.separateur;
  for (const ys of d.separateurs) {
    ctx.beginPath();
    ctx.moveTo(d.gauche, Math.round(ys) + 0.5);
    ctx.lineTo(droite, Math.round(ys) + 0.5);
    ctx.stroke();
  }

  // Traces.
  ctx.strokeStyle = COULEURS.trace;
  ctx.lineWidth = 1;
  for (const l of d.lignes) {
    const pts = pointsTrace(l, s, d, p);
    if (pts.x.length < 2) continue;
    ctx.beginPath();
    ctx.moveTo(pts.x[0] as number, pts.y[0] as number);
    for (let k = 1; k < pts.x.length; k++) ctx.lineTo(pts.x[k] as number, pts.y[k] as number);
    ctx.stroke();
  }

  // Marqueur « Stim » à t = 0, et fin de stimulation en pointillé.
  ctx.strokeStyle = COULEURS.marqueur;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(x(0), d.haut - 4);
  ctx.lineTo(x(0), bas);
  ctx.stroke();
  if (s.dureeStimS > 0) {
    ctx.setLineDash([6, 4]);
    ctx.beginPath();
    ctx.moveTo(x(s.dureeStimS), d.haut);
    ctx.lineTo(x(s.dureeStimS), bas);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  ctx.fillStyle = COULEURS.marqueur;
  ctx.font = "bold 12px system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "bottom";
  ctx.fillText("Stim", x(0), d.haut - 5);
  ctx.restore();

  // Libellés des dérivations, puis noms des groupes (texte vertical, à gauche).
  ctx.fillStyle = COULEURS.texte;
  ctx.font = "12px system-ui, sans-serif";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const l of d.lignes) ctx.fillText(l.libelle, d.gauche - 8, l.base);
  ctx.font = "600 12px system-ui, sans-serif";
  ctx.textAlign = "center";
  for (const g of d.groupes) {
    const nom = NOMS_GROUPES[g.nom];
    if (!nom) continue;
    ctx.save();
    ctx.translate(COLONNE_GROUPE / 2 + 2, (g.haut + g.bas) / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.fillText(nom, 0, 0);
    ctx.restore();
  }

  // Bande des graduations du temps, en secondes relatives.
  ctx.fillStyle = COULEURS.axe;
  ctx.fillRect(d.gauche, bas, d.largeur, AXE);
  ctx.strokeStyle = COULEURS.bordAxe;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(d.gauche, Math.round(bas) + 0.5);
  ctx.lineTo(droite, Math.round(bas) + 0.5);
  ctx.stroke();
  const pas = p.pageS <= 10 ? 1 : 5;
  ctx.fillStyle = COULEURS.texte;
  ctx.font = "12px system-ui, sans-serif";
  ctx.textBaseline = "top";
  for (let t = Math.ceil(p.debutS / pas) * pas; t <= p.debutS + p.pageS + 1e-9; t += pas) {
    const xt = x(t);
    ctx.beginPath();
    ctx.moveTo(Math.round(xt) + 0.5, bas);
    ctx.lineTo(Math.round(xt) + 0.5, bas + 5);
    ctx.stroke();
    ctx.textAlign = xt > droite - 20 ? "right" : xt < d.gauche + 20 ? "left" : "center";
    ctx.fillText(`${nombre(t)} s`, xt, bas + 8);
  }

  // Barre d'échelle : 50 µV sur 1 s, en bas à droite, sous la bande des graduations.
  const hBarre = hauteurBarre(p);
  const lBarre = d.largeur / p.pageS;
  const xb = droite - lBarre;
  const yb = bas + AXE + hBarre + 6;
  ctx.strokeStyle = COULEURS.texte;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(xb, yb - hBarre);
  ctx.lineTo(xb, yb);
  ctx.lineTo(xb + lBarre, yb);
  ctx.stroke();
  ctx.font = "11px system-ui, sans-serif";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  ctx.fillText("50 µV", xb - 5, yb - hBarre / 2);
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  ctx.fillText("1 s", xb + lBarre / 2, yb + 3);

  ctx.restore();
  return d;
}
