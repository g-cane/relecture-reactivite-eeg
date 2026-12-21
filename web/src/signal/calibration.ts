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

/**
 * Appelle `rappel` à chaque changement de devicePixelRatio ; renvoie la fonction d'arrêt.
 * Trois sources, car aucune n'est garantie partout : la requête média de résolution, le
 * redimensionnement de la fenêtre, et une vérification chaque seconde.
 */
export function surveillerZoom(rappel: (dpr: number) => void, periodeMs = 1000): () => void {
  let connu = window.devicePixelRatio || 1;
  let arreterMq = () => {};
  const verifier = () => {
    const dpr = window.devicePixelRatio || 1;
    if (dpr === connu) return;
    connu = dpr;
    armer();
    rappel(dpr);
  };
  const armer = () => {
    arreterMq();
    const mq = matchMedia(`(resolution: ${connu}dppx)`);
    mq.addEventListener("change", verifier, { once: true });
    arreterMq = () => mq.removeEventListener("change", verifier);
  };
  armer();
  window.addEventListener("resize", verifier);
  const minuterie = setInterval(verifier, periodeMs);
  return () => {
    arreterMq();
    window.removeEventListener("resize", verifier);
    clearInterval(minuterie);
  };
}
