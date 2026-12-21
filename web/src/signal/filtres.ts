// Filtres d'affichage (§ 6.3) : sections du second ordre calculées par scipy
// (filtres_sos.json), appliquées aller-retour comme scipy.signal.sosfiltfilt :
// prolongement impair de padlen échantillons à chaque bord, conditions initiales
// zi × premier échantillon, puis filtrage du signal retourné.
import table from "./filtres_sos.json";

export interface ReglageFiltres {
  passeHautHz: number;
  passeBasHz: number;
  coupeBande: boolean;
}

interface Coefficients {
  sos: number[][];
  zi: number[][];
  padlen: number;
}

export const FS_FILTRES_HZ: number = table.fs_Hz;
export const PASSE_HAUT_HZ: readonly number[] = table.passe_haut_Hz;
export const PASSE_BAS_HZ: readonly number[] = table.passe_bas_Hz;
export const COUPE_BANDE_HZ: number = table.coupe_bande_Hz;

const REGLAGES = table.reglages as Record<string, Coefficients>;

export function cleReglage(r: ReglageFiltres): string {
  return `${String(r.passeHautHz)}|${String(r.passeBasHz)}|${r.coupeBande ? 1 : 0}`;
}

export function coefficients(r: ReglageFiltres): Coefficients {
  const c = REGLAGES[cleReglage(r)];
  if (!c) throw new Error("réglage de filtre inconnu");
  return c;
}

/** Filtrage direct (forme directe II transposée), section après section, en place. */
export function sosfilt(sos: number[][], x: Float64Array, zi: number[][], x0: number): void {
  for (let s = 0; s < sos.length; s++) {
    const [b0, b1, b2, , a1, a2] = sos[s] as number[];
    const z = zi[s] as number[];
    let z0 = (z[0] as number) * x0;
    let z1 = (z[1] as number) * x0;
    for (let i = 0; i < x.length; i++) {
      const xi = x[i] as number;
      const yi = (b0 as number) * xi + z0;
      z0 = (b1 as number) * xi - (a1 as number) * yi + z1;
      z1 = (b2 as number) * xi - (a2 as number) * yi;
      x[i] = yi;
    }
    // La section suivante démarre de ses propres conditions initiales × x0 :
    // c'est ainsi que sosfilt_zi est défini pour la cascade.
  }
}

/** Équivalent de scipy.signal.sosfiltfilt(sos, x) (padtype « odd », padlen par défaut). */
export function filtfilt(c: Coefficients, x: Float64Array): Float64Array {
  const n = x.length;
  const p = c.padlen;
  if (n <= p) throw new Error("signal trop court pour le filtrage");
  const ext = new Float64Array(n + 2 * p);
  const premier = x[0] as number;
  const dernier = x[n - 1] as number;
  for (let i = 0; i < p; i++) ext[i] = 2 * premier - (x[p - i] as number);
  ext.set(x, p);
  for (let i = 0; i < p; i++) ext[p + n + i] = 2 * dernier - (x[n - 2 - i] as number);
  sosfilt(c.sos, ext, c.zi, ext[0] as number);
  ext.reverse();
  sosfilt(c.sos, ext, c.zi, ext[0] as number);
  ext.reverse();
  return ext.slice(p, p + n);
}

export function filtrer(r: ReglageFiltres, x: Float64Array): Float64Array {
  return filtfilt(coefficients(r), x);
}

/** Filtres actifs, tels que le bouton « Filtres » les affiche : « 0,5–70 Hz · 50 Hz ». */
export function decrireFiltres(r: ReglageFiltres): string {
  const nb = (v: number) => String(v).replace(".", ",");
  return `${nb(r.passeHautHz)}–${nb(r.passeBasHz)} Hz` + (r.coupeBande ? ` · ${COUPE_BANDE_HZ} Hz` : "");
}
