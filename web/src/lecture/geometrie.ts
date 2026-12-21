// Géométrie de l'écran de lecture (§ 6.3) : pages, bornes de navigation,
// conversions temps → abscisse et µV → ordonnée (négativité vers le haut).

export const PAGES_S = [10, 20, 30] as const;
export type DureePage = (typeof PAGES_S)[number];
export const PAGE_DEFAUT_S: DureePage = 20;

export function estDureePage(v: unknown): v is DureePage {
  return (PAGES_S as readonly unknown[]).includes(v);
}

/** Longueur suivante dans le cycle 10 → 20 → 30 → 10 s (touche P). */
export function pageSuivante(pageS: DureePage): DureePage {
  return PAGES_S[(PAGES_S.indexOf(pageS) + 1) % PAGES_S.length] as DureePage;
}

export interface Bornes {
  /** Début de page minimal et maximal, en secondes relatives au marqueur. */
  min: number;
  max: number;
}

/**
 * Navigation bornée à [−avant ; +après] autour du début de la stimulation (t = 0),
 * la même pour tous les segments : la page entière reste dans cet intervalle.
 */
export function bornesPage(avantS: number, apresS: number, pageS: number): Bornes {
  const min = -avantS;
  return { min, max: Math.max(min, apresS - pageS) };
}

export function borner(debutS: number, b: Bornes): number {
  return Math.min(b.max, Math.max(b.min, debutS));
}

/**
 * Début de la page qui contient l'instant `tS` (clic sur la frise) : la page est
 * centrée sur `tS`, puis bornée ; elle contient toujours `tS` si `tS` est dans la fenêtre.
 */
export function pageContenant(tS: number, pageS: number, b: Bornes): number {
  return borner(tS - pageS / 2, b);
}

/**
 * Abscisse (px) d'un instant sur la frise de position : `minS` (début de la
 * fenêtre) au bord gauche, `maxS` (fin) au bord droit, croissante entre les deux.
 */
export function abscisseFrise(tS: number, minS: number, maxS: number, gauche: number, largeur: number): number {
  return gauche + ((tS - minS) / (maxS - minS)) * largeur;
}

/** Inverse d'`abscisseFrise`, bornée à [minS ; maxS] (clic sur la frise). */
export function tempsFrise(xPx: number, minS: number, maxS: number, gauche: number, largeur: number): number {
  const u = (xPx - gauche) / Math.max(1, largeur);
  return minS + Math.min(1, Math.max(0, u)) * (maxS - minS);
}

/**
 * Repères de la frise : un toutes les `pasS` secondes, de `minS` à `maxS`. t = 0 est
 * le marqueur « Stim » ; les autres portent leur temps signé (« −40 s »… « +40 s »).
 */
export function reperesFrise(minS: number, maxS: number, pasS = 10): { t: number; libelle: string }[] {
  const reperes: { t: number; libelle: string }[] = [];
  for (let t = Math.ceil(minS / pasS) * pasS; t <= maxS; t += pasS) {
    const libelle = t === 0 ? "Stim" : `${t > 0 ? "+" : "−"}${Math.abs(t)} s`;
    reperes.push({ t: t + 0, libelle });
  }
  return reperes;
}

/** Page centrée sur t = 0 (à l'ouverture et sur « Origine »). */
export function debutCentre(pageS: number, b: Bornes): number {
  return borner(-pageS / 2, b);
}

/** Ordonnée d'une valeur en µV : une valeur négative monte (y plus petit). */
export function ordonnee(base: number, valeurUv: number, pxParMm: number, uvParMm: number): number {
  return base + (valeurUv * pxParMm) / uvParMm;
}

export function abscisse(tS: number, debutS: number, pageS: number, gauche: number, largeur: number): number {
  return gauche + ((tS - debutS) / pageS) * largeur;
}

/** Base de temps effective en mm/s. */
export function mmParSeconde(largeurTracePx: number, pxParMm: number, pageS: number): number {
  return largeurTracePx / pxParMm / pageS;
}

/** Palier de sensibilité voisin : +1 agrandit les tracés (µV/mm plus petit), −1 les réduit. */
export function palierVoisin(paliers: readonly number[], actuel: number, sens: 1 | -1): number {
  const tries = [...paliers].sort((a, b) => a - b);
  const i = tries.indexOf(actuel);
  if (i < 0) return actuel;
  const j = Math.min(tries.length - 1, Math.max(0, i - sens));
  return tries[j] as number;
}
