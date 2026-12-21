// Bandeau de largeur (§ 6.1) : largeur physique du tracé, texte ; largeur de départ de
// la calibration après un changement de zoom.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { LARGEUR_TRACE_MIN_MM_DEFAUT, largeurTraceMm, texteBandeauLargeur } from "../src/ecrans/largeur";
import { largeurDepart } from "../src/ecrans/calibration";
import { calibrationValable, calibrer, LARGEUR_CARTE_MM } from "../src/signal/calibration";

describe("largeur physique du tracé", () => {
  it("largeur en px CSS / px par mm de la calibration, indépendante du devicePixelRatio", () => {
    // Portable de 14 pouces à 150 % : 854 px CSS à 4,27 px/mm.
    expect(largeurTraceMm({ largeurPx: 854, pxParMm: 4.27 })).toBeCloseTo(200, 0);
    // Fenêtre de 1272 px à 100 % : 857,5 px à 3,43 px/mm.
    expect(largeurTraceMm({ largeurPx: 857.5, pxParMm: 3.43 })).toBeCloseTo(250, 0);
    // Écran de 24 pouces (531 mm pour 1920 px) : 1520 px.
    expect(largeurTraceMm({ largeurPx: 1520, pxParMm: 1920 / 531 })).toBeCloseTo(420, 0);
  });

  it("seuil de 300 mm, lu dans config_lecture.yaml", () => {
    expect(LARGEUR_TRACE_MIN_MM_DEFAUT).toBe(300);
    const yaml = readFileSync(new URL("../../config_lecture.yaml", import.meta.url), "utf-8");
    expect(yaml).toMatch(/^largeur_trace_min_mm: 300\b/m);
  });

  it("texte du bandeau : largeur en cm, page, base de temps ; sans F11", () => {
    const t = texteBandeauLargeur({ largeurPx: 854, pxParMm: 4.27, pageS: 30, mmParS: 854 / 4.27 / 30 });
    expect(t).toBe(
      "Zone de tracé étroite (20,0 cm) : en page de 30 s, la base de temps est de 6,7 mm/s. " +
        "Si possible, utilisez un écran plus grand (22 pouces ou plus). Sinon, agrandissez la " +
        "fenêtre au maximum. Vous pouvez aussi réduire le zoom du navigateur (Ctrl et −) pour " +
        "gagner un peu de place : l'outil vous fera alors refaire la calibration.",
    );
    expect(t).not.toContain("F11");
  });
});

describe("calibration et zoom", () => {
  it("une calibration ne vaut que pour son devicePixelRatio", () => {
    const c = calibrer(365.5, 1.5, new Date(0));
    expect(c.pxParMm).toBeCloseTo(365.5 / LARGEUR_CARTE_MM, 9);
    expect(calibrationValable(c, 1.5)).toBe(true);
    expect(calibrationValable(c, 1.25)).toBe(false);
    expect(calibrationValable(null, 1)).toBe(false);
  });

  it("rectangle de départ : l'ancienne largeur ramenée au nouveau zoom, au demi-px", () => {
    const c = calibrer(323.5, 1, new Date(0));
    expect(largeurDepart(c, 1.25)).toBe(259);
    expect(largeurDepart(c, 0.8)).toBe(404.5);
    expect(largeurDepart(c, 1)).toBe(323.5);
    expect(largeurDepart(null, 2)).toBe(323.5);
  });
});
