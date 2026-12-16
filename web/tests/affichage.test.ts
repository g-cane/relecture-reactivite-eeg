// Calibration, sensibilité et géométrie de l'affichage (§ 9).
import { describe, expect, it } from "vitest";
import {
  borner,
  bornesPage,
  debutCentre,
  mmParSeconde,
  palierVoisin,
} from "../src/lecture/geometrie";
import { PreparateurSignal } from "../src/lecture/signal";
import { dessiner, disposer, type Pinceau, pointsTrace } from "../src/lecture/trace";
import type { Segment } from "../src/relec/paquet";
import { calibrationValable, calibrer, LARGEUR_CARTE_MM } from "../src/signal/calibration";
import { VOIES } from "../src/signal/montages";

const FS = 256;
const PALIERS = [3, 5, 7, 10, 15, 20, 30, 50, 70, 100];
const FILTRES = { passeHautHz: 0.5, passeBasHz: 70, coupeBande: true };

/** Segment de 90 s : sinusoïde de 10 Hz, 100 µV crête à crête, sur Fp1 ; le reste à zéro. */
function segmentSinus(): Segment {
  const nUtile = 90 * FS;
  const nTotal = nUtile;
  const echelle = 0.1;
  const donnees = new Int16Array(VOIES.length * nTotal);
  for (let j = 0; j < nUtile; j++) {
    donnees[j] = Math.round((50 * Math.sin((2 * Math.PI * 10 * j) / FS)) / echelle);
  }
  return {
    meta: {
      store_id: "x",
      fs: FS,
      voies: [...VOIES],
      ecg_present: true,
      echelles_uV: VOIES.map(() => echelle),
      i_t0: 45 * FS,
      n_utile: nUtile,
      n_total: nTotal,
    },
    donnees,
    effacer: () => donnees.fill(0),
  };
}

describe("calibration", () => {
  it("donne des px par mm à partir de la largeur de la carte", () => {
    const c = calibrer(342.4, 1, new Date(0));
    expect(c.pxParMm).toBeCloseTo(342.4 / LARGEUR_CARTE_MM, 12);
    expect(c.pxParMm).toBeCloseTo(4, 12);
  });

  it("refuse une largeur absurde", () => {
    expect(() => calibrer(20, 1, new Date())).toThrow(RangeError);
    expect(() => calibrer(Number.NaN, 1, new Date())).toThrow(RangeError);
  });

  it("devient caduque si le zoom (devicePixelRatio) change", () => {
    const c = calibrer(320, 1.25, new Date());
    expect(calibrationValable(c, 1.25)).toBe(true);
    expect(calibrationValable(c, 1)).toBe(false);
    expect(calibrationValable(null, 1)).toBe(false);
  });
});

describe("sensibilité", () => {
  it.each([
    [3.2, 10],
    [3.78, 10],
    [5.1, 10],
    [3.78, 7],
  ])(
    "une sinusoïde de 10 Hz et 100 µV crête à crête mesure 100/S mm (± 0,5 mm) à %f px/mm, S = %f µV/mm",
    (pxParMm, uvParMm) => {
      const s = new PreparateurSignal(segmentSinus()).preparer(FILTRES);
      const p = {
        largeur: 1600,
        hauteur: 900,
        pxParMm,
        uvParMmEeg: uvParMm,
        uvParMmEcg: 100,
        debutS: -5,
        pageS: 10,
      };
      const d = disposer(s, p);
      const ligne = d.lignes.find((l) => l.libelle === "Fp1–T3");
      expect(ligne).toBeDefined();
      const { y } = pointsTrace(ligne!, s, d, p);
      const crete = (Math.max(...y) - Math.min(...y)) / pxParMm;
      expect(Math.abs(crete - 100 / uvParMm)).toBeLessThanOrEqual(0.5);
      if (uvParMm === 10) expect(crete).toBeGreaterThan(9.5);
    },
  );

  it("passe au palier voisin : + agrandit (µV/mm plus petit), − réduit", () => {
    expect(palierVoisin(PALIERS, 10, 1)).toBe(7);
    expect(palierVoisin(PALIERS, 10, -1)).toBe(15);
    expect(palierVoisin(PALIERS, 3, 1)).toBe(3);
    expect(palierVoisin(PALIERS, 100, -1)).toBe(100);
  });
});

describe("pages et navigation", () => {
  it("borne la navigation à [−40 s ; +40 s] autour du début", () => {
    const b10 = bornesPage(40, 40, 10);
    expect(b10).toEqual({ min: -40, max: 30 });
    expect(borner(-100, b10)).toBe(-40);
    expect(borner(100, b10)).toBe(30);
    expect(bornesPage(40, 40, 30)).toEqual({ min: -40, max: 10 });
  });

  it("centre la page sur t = 0 à l'ouverture", () => {
    expect(debutCentre(10, bornesPage(40, 40, 10))).toBe(-5);
    expect(debutCentre(30, bornesPage(40, 40, 30))).toBe(-15);
  });

  it("affiche la base de temps effective", () => {
    expect(mmParSeconde(1200, 4, 10)).toBe(30);
  });
});

describe("rendu", () => {
  function fauxContexte() {
    const textes: string[] = [];
    const chemins: number[] = [];
    const pointilles: number[][] = [];
    let n = 0;
    const ctx = {
      save() {},
      restore() {},
      beginPath() {
        chemins.push(n);
        n = 0;
      },
      moveTo() {
        n++;
      },
      lineTo() {
        n++;
      },
      stroke() {},
      rect() {},
      clip() {},
      fillRect() {},
      clearRect() {},
      fillText(t: string) {
        textes.push(t);
      },
      setLineDash(motif: number[]) {
        if (motif.length > 0) pointilles.push(motif);
      },
      translate() {},
      rotate() {},
      strokeStyle: "",
      fillStyle: "",
      lineWidth: 1,
      font: "",
      textAlign: "left",
      textBaseline: "top",
    } as unknown as Pinceau;
    return { ctx, textes, pointilles, chemins: () => [...chemins, n] };
  }

  it("dessine 14 traces nommées, le marqueur, l'axe en secondes et la barre d'échelle", () => {
    const s = new PreparateurSignal(segmentSinus()).preparer(FILTRES);
    const f = fauxContexte();
    const p = {
      largeur: 1500,
      hauteur: 900,
      pxParMm: 3.78,
      uvParMmEeg: 10,
      uvParMmEcg: 100,
      debutS: -15,
      pageS: 30,
    };
    const d = dessiner(f.ctx, s, p);
    expect(d.lignes).toHaveLength(14);
    expect(d.separateurs).toHaveLength(2);
    for (const l of d.lignes) expect(f.textes).toContain(l.libelle);
    expect(f.textes).toEqual(expect.arrayContaining(["Stim", "50 µV", "1 s", "0 s", "−15 s", "15 s"]));
    // Une trace de 30 s à 256 Hz : au moins 7680 points.
    expect(Math.max(...f.chemins())).toBeGreaterThanOrEqual(30 * FS);
    // Un seul repère de stimulation : le marqueur, sans ligne en pointillé.
    expect(f.textes.filter((t) => t === "Stim")).toHaveLength(1);
    expect(f.pointilles).toEqual([]);
  });

  it("omet la ligne ECG si l'ECG manque", () => {
    const seg = segmentSinus();
    seg.meta.ecg_present = false;
    const s = new PreparateurSignal(seg).preparer(FILTRES);
    const d = disposer(s, {
      largeur: 1500,
      hauteur: 900,
      pxParMm: 3.78,
      uvParMmEeg: 10,
      uvParMmEcg: 100,
      debutS: -5,
      pageS: 10,
    });
    expect(d.lignes.map((l) => l.libelle)).not.toContain("ECG");
    expect(d.lignes).toHaveLength(13);
  });

  it("efface les signaux en clair", () => {
    const prep = new PreparateurSignal(segmentSinus());
    const s = prep.preparer(FILTRES);
    const v = s.groupes[0]?.lignes[0]?.valeursUv as Float64Array;
    prep.effacer();
    expect(v.every((x) => x === 0)).toBe(true);
  });
});

describe("bande des graduations", () => {
  it("les QRS de l'ECG, dessinés vers le bas, n'atteignent pas la bande", () => {
    const seg = segmentSinus();
    const { n_total, n_utile } = seg.meta;
    for (let j = 0; j < n_utile; j += FS) seg.donnees[8 * n_total + j] = 9500; // 950 µV
    const s = new PreparateurSignal(seg).preparer(FILTRES);
    for (const [hauteur, uvParMmEcg] of [
      [900, 100],
      [650, 100],
      [650, 50],
    ]) {
      const p = { largeur: 1500, hauteur, pxParMm: 3.78, uvParMmEeg: 10, uvParMmEcg, debutS: -5, pageS: 10 };
      const d = disposer(s, p as Parameters<typeof disposer>[1]);
      const ecg = d.lignes.at(-1);
      expect(ecg?.libelle).toBe("ECG");
      const { y } = pointsTrace(ecg!, s, d, p as Parameters<typeof disposer>[1]);
      expect(Math.max(...y)).toBeLessThan(d.hautAxe);
    }
  });
});
