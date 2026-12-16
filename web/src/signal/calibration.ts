// Calibration de l'écran (§ 6.1) : on ajuste un rectangle à la largeur d'une carte
// bancaire (85,60 mm), ce qui donne des pixels CSS par millimètre. Une calibration
// n'est valable que pour le devicePixelRatio (zoom du navigateur) où elle a été faite.

export const LARGEUR_CARTE_MM = 85.6;
/** Valeur nominale CSS (96 px par pouce), utilisée seulement avant calibration. */
export const PX_PAR_MM_NOMINAL = 96 / 25.4;
export const LARGEUR_CARTE_MIN_PX = 150;
export const LARGEUR_CARTE_MAX_PX = 900;

export interface Calibration {
  largeurCartePx: number;
  pxParMm: number;
  devicePixelRatio: number;
  date: string;
}

export function calibrer(largeurCartePx: number, devicePixelRatio: number, date: Date): Calibration {
  if (
    !Number.isFinite(largeurCartePx) ||
    largeurCartePx < LARGEUR_CARTE_MIN_PX ||
    largeurCartePx > LARGEUR_CARTE_MAX_PX
  ) {
    throw new RangeError("largeur de carte hors des bornes");
  }
  return {
    largeurCartePx,
    pxParMm: largeurCartePx / LARGEUR_CARTE_MM,
    devicePixelRatio,
    date: date.toISOString(),
  };
}

/** Faux si le zoom (devicePixelRatio) a changé depuis la calibration : il faut la refaire. */
export function calibrationValable(c: Calibration | null, devicePixelRatio: number): boolean {
  return c !== null && Math.abs(c.devicePixelRatio - devicePixelRatio) < 1e-6;
}

/** Appelle `rappel` à chaque changement de devicePixelRatio ; renvoie la fonction d'arrêt. */
export function surveillerZoom(rappel: (dpr: number) => void): () => void {
  let arret = () => {};
  const armer = () => {
    const mq = matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`);
    const surChangement = () => {
      rappel(window.devicePixelRatio);
      armer();
    };
    mq.addEventListener("change", surChangement, { once: true });
    arret = () => mq.removeEventListener("change", surChangement);
  };
  armer();
  return () => arret();
}
