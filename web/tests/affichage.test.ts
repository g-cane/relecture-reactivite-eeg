// Calibration, sensibilité et géométrie de l'affichage (§ 9).
import { describe, expect, it } from "vitest";
import {
  abscisse,
  abscisseFrise,
  borner,
  bornesPage,
  debutCentre,
  estDureePage,
  mmParSeconde,
  PAGE_DEFAUT_S,
  pageSuivante,
  pageContenant,
  palierVoisin,
  reperesFrise,
  tempsFrise,
} from "../src/lecture/geometrie";
import { readFileSync } from "node:fs";
import { HAUTEUR_FRISE } from "../src/lecture/frise";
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

/** Segment de 90 s (fenêtre extraite : −45 s à +45 s) : T3 = f(t), t en s depuis le marqueur ; le reste à zéro. */
function segmentT3(f: (tS: number) => number): Segment {
  const nUtile = 90 * FS;
  const iT0 = 45 * FS;
  const echelle = 0.1;
  const donnees = new Int16Array(VOIES.length * nUtile);
  const k = VOIES.indexOf("T3");
  for (let j = 0; j < nUtile; j++) donnees[k * nUtile + j] = Math.round(f((j - iT0) / FS) / echelle);
  return {
    meta: {
      store_id: "x",
      fs: FS,
      voies: [...VOIES],
      ecg_present: false,
      echelles_uV: VOIES.map(() => echelle),
      i_t0: iT0,
      n_utile: nUtile,
      n_total: nUtile,
    },
    donnees,
    effacer: () => donnees.fill(0),
  };
}

/** Motif sur T3 : 0 avant −1 s, plateau de A µV de −1 s à 0, puis rampes croissantes de 1 s qui retombent à 0. */
const A_UV = 60;
const dentsDeScie = (t: number) => (t < -1 ? 0 : t < 0 ? A_UV : A_UV * (t - Math.floor(t)));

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

describe("frise de position : conversion temps ↔ abscisse", () => {
  // Fenêtre de la configuration : −40 s à +40 s ; zone utile de la frise de 95 à 1605 px.
  const [MIN, MAX, G, L] = [-40, 40, 95, 1510];

  it("place −40 s au bord gauche, +40 s au bord droit et le marqueur (t = 0) au milieu, à 40 s", () => {
    expect(abscisseFrise(MIN, MIN, MAX, G, L)).toBe(G);
    expect(abscisseFrise(MAX, MIN, MAX, G, L)).toBe(G + L);
    expect(abscisseFrise(0, MIN, MAX, G, L)).toBe(G + L / 2);
    expect(abscisseFrise(0, MIN, MAX, G, L) - G).toBeCloseTo((40 / 80) * L, 9);
  });

  it("est strictement croissante : un instant plus tardif est plus à droite", () => {
    for (let t = MIN; t < MAX; t += 0.5) {
      expect(abscisseFrise(t + 0.5, MIN, MAX, G, L)).toBeGreaterThan(abscisseFrise(t, MIN, MAX, G, L));
    }
  });

  it("le clic (abscisse → temps) est l'inverse exact, borné à la fenêtre", () => {
    for (let t = MIN; t <= MAX; t += 2.5) {
      expect(tempsFrise(abscisseFrise(t, MIN, MAX, G, L), MIN, MAX, G, L)).toBeCloseTo(t, 9);
    }
    expect(tempsFrise(G, MIN, MAX, G, L)).toBe(MIN);
    expect(tempsFrise(G + L, MIN, MAX, G, L)).toBe(MAX);
    expect(tempsFrise(0, MIN, MAX, G, L)).toBe(MIN);
    expect(tempsFrise(5000, MIN, MAX, G, L)).toBe(MAX);
  });

  it("un clic ouvre la page qui contient l'instant cliqué, en pages de 10 s comme de 30 s", () => {
    for (const page of [10, 30]) {
      const b = bornesPage(40, 40, page);
      for (let t = MIN; t <= MAX; t += 0.25) {
        const debut = pageContenant(t, page, b);
        expect(debut).toBeGreaterThanOrEqual(b.min);
        expect(debut).toBeLessThanOrEqual(b.max);
        expect(t).toBeGreaterThanOrEqual(debut);
        expect(t).toBeLessThanOrEqual(debut + page);
      }
    }
  });
});

describe("frise de position : repères toutes les 10 s", () => {
  it("de −40 s à +40 s, le marqueur Stim à 0", () => {
    const r = reperesFrise(-40, 40);
    expect(r.map((x) => x.t)).toEqual([-40, -30, -20, -10, 0, 10, 20, 30, 40]);
    expect(r.map((x) => x.libelle)).toEqual([
      "−40 s",
      "−30 s",
      "−20 s",
      "−10 s",
      "Stim",
      "+10 s",
      "+20 s",
      "+30 s",
      "+40 s",
    ]);
  });

  it("régulièrement espacés sur la frise, de son bord gauche à son bord droit", () => {
    const xs = reperesFrise(-40, 40).map((r) => abscisseFrise(r.t, -40, 40, 95, 1510));
    expect(xs[0]).toBe(95);
    expect(xs.at(-1)).toBe(95 + 1510);
    expect(xs[4]).toBe(95 + 1510 / 2);
    for (let i = 1; i < xs.length; i++) expect(xs[i]! - xs[i - 1]!).toBeCloseTo(1510 / 8, 9);
  });

  it("la hauteur du canvas (CSS) est celle du dessin", () => {
    const css = readFileSync(new URL("../src/style.css", import.meta.url), "utf-8");
    const bloc = css.slice(css.indexOf(".zone-frise .frise {"));
    expect(bloc.slice(0, bloc.indexOf("}"))).toContain(`height: ${HAUTEUR_FRISE}px;`);
  });
});

describe("frise de position : état après navigation", () => {
  const [MIN, MAX, G, L] = [-40, 40, 95, 1510];
  /** Barre de la page sur la frise : [gauche, droite] en px. */
  const barre = (debut: number, page: number): [number, number] => [
    abscisseFrise(debut, MIN, MAX, G, L),
    abscisseFrise(debut + page, MIN, MAX, G, L),
  ];

  for (const page of [10, 30]) {
    it(`page de ${page} s : « page suivante » pousse la barre à droite jusqu'au bord, « précédente » jusqu'au bord gauche`, () => {
      const b = bornesPage(40, 40, page);
      let debut = debutCentre(page, b);
      // À l'ouverture : la barre est centrée sur le marqueur.
      const [g0, d0] = barre(debut, page);
      expect((g0 + d0) / 2).toBeCloseTo(abscisseFrise(0, MIN, MAX, G, L), 9);
      // Page suivante (même pas que le bouton et la flèche →) : la barre va vers la droite.
      let precedente = g0;
      for (;;) {
        const suivant = borner(debut + page, b);
        if (suivant === debut) break;
        debut = suivant;
        const [g] = barre(debut, page);
        expect(g).toBeGreaterThan(precedente);
        precedente = g;
      }
      expect(debut).toBe(MAX - page);
      expect(barre(debut, page)[1]).toBe(G + L); // dernière page : collée à droite
      // Page précédente : la barre revient vers la gauche.
      for (;;) {
        const avant = borner(debut - page, b);
        if (avant === debut) break;
        debut = avant;
        const [g] = barre(debut, page);
        expect(g).toBeLessThan(precedente);
        precedente = g;
      }
      expect(debut).toBe(MIN);
      expect(barre(debut, page)[0]).toBe(G); // première page : collée à gauche
      // La largeur de la barre est la part de la fenêtre affichée.
      const [g, d] = barre(debut, page);
      expect(d - g).toBeCloseTo((page / 80) * L, 9);
    });
  }

  it("frise et tracé suivent le même sens : l'instant au bord gauche du tracé est au bord gauche de la barre", () => {
    for (const debut of [-40, -5, 12, 30]) {
      const page = 10;
      // Tracé : le début de la page est au bord gauche de la zone des traces.
      expect(abscisse(debut, debut, page, 95, 1510)).toBe(95);
      expect(abscisse(debut + page, debut, page, 95, 1510)).toBe(95 + 1510);
      // Frise : le même instant est au bord gauche de la barre.
      expect(barre(debut, page)[0]).toBe(abscisseFrise(debut, MIN, MAX, G, L));
    }
  });
});

describe("sens du temps dans le tracé", () => {
  const P = { largeur: 1510, hauteur: 900, pxParMm: 3.78, uvParMmEeg: 10, uvParMmEcg: 100 };

  it("rampe croissante sur T3 (sans filtre) : Fp1–T3 monte de gauche à droite, le marqueur tombe à 40 s", () => {
    // Fp1–T3 = Fp1 − T3 = −rampe : la négativité est vers le haut, le tracé monte.
    const nUtile = 90 * FS;
    const iT0 = 45 * FS;
    const rampe = Float64Array.from({ length: nUtile }, (_, j) => -(j / FS));
    const signal = {
      groupes: [{ nom: "longitudinal", lignes: [{ derivation: { libelle: "Fp1–T3", a: "Fp1", b: "T3", ecg: false }, valeursUv: rampe }] }],
      fs: FS,
      iT0,
      nUtile,
    } as unknown as Parameters<typeof disposer>[0];
    for (const [debutS, pageS] of [[-40, 10], [-5, 10], [30, 10], [-40, 30], [10, 30]] as const) {
      const p = { ...P, debutS, pageS };
      const d = disposer(signal, p);
      const { x, y } = pointsTrace(d.lignes[0]!, signal, d, p);
      for (let k = 1; k < x.length; k++) {
        expect(x[k]!).toBeGreaterThan(x[k - 1]!); // le temps avance de gauche à droite
        expect(y[k]!).toBeLessThan(y[k - 1]!); // la rampe monte à l'écran
      }
      // Le bord gauche de la page est bien l'instant debutS.
      const k0 = Math.round(debutS * FS + iT0) - Math.max(0, Math.floor(debutS * FS + iT0) - 1);
      expect(x[k0]!).toBeCloseTo(d.gauche, 6);
    }
    // Le marqueur (t = 0) est l'échantillon i_t0, 40 s après le début de la fenêtre affichée (−40 s).
    expect(iT0 - (45 - 40) * FS).toBe(40 * FS);
    expect(abscisse(0, -40, 80, 0, 80)).toBe(40);
  });

  it("dents de scie à travers les vrais filtres : montée brutale à −1 s, chutes à 0, 1, 2… s, rampes montantes", () => {
    const s = new PreparateurSignal(segmentT3(dentsDeScie)).preparer(FILTRES);
    const p = { ...P, debutS: -5, pageS: 10 };
    const d = disposer(s, p);
    const ligne = d.lignes.find((l) => l.libelle === "Fp1–T3")!;
    const { x, y } = pointsTrace(ligne, s, d, p);
    const pxParS = d.largeur / p.pageS;
    const xStim = abscisse(0, p.debutS, p.pageS, d.gauche, d.largeur);
    // Sauts : variation de plus de la moitié de A sur 4 échantillons (≈ 16 ms).
    const seuil = (A_UV / 2) * (P.pxParMm / P.uvParMmEeg);
    const sauts: { x: number; sens: number }[] = [];
    for (let k = 0; k + 4 < y.length; k++) {
      const dy = y[k + 4]! - y[k]!;
      if (Math.abs(dy) > seuil && (sauts.length === 0 || x[k]! - sauts.at(-1)!.x > 20)) {
        let m = k; // point de pente maximale dans le saut
        for (let i = k; i < k + 4; i++) if (Math.abs(y[i + 1]! - y[i]!) > Math.abs(y[m + 1]! - y[m]!)) m = i;
        sauts.push({ x: (x[m]! + x[m + 1]!) / 2, sens: Math.sign(dy) });
      }
    }
    // Une seule montée brutale (y diminue), à −1 s ; puis des chutes (y augmente) à 0, 1, … 5 s.
    const montees = sauts.filter((v) => v.sens < 0);
    const chutes = sauts.filter((v) => v.sens > 0);
    expect(montees).toHaveLength(1);
    expect(montees[0]!.x).toBeCloseTo(xStim - pxParS, -1);
    expect(chutes.map((v) => Math.round((v.x - xStim) / pxParS) + 0)).toEqual([0, 1, 2, 3, 4, 5]);
    expect(Math.abs(chutes[0]!.x - xStim)).toBeLessThan(2); // la première chute est sous le marqueur
    // Entre deux chutes, le tracé monte de gauche à droite.
    for (let t = 0; t < 4; t++) {
      const i1 = x.findIndex((v) => v >= xStim + (t + 0.2) * pxParS);
      const i2 = x.findIndex((v) => v >= xStim + (t + 0.8) * pxParS);
      expect(y[i2]!).toBeLessThan(y[i1]! - 0.3 * (A_UV / 2) * (P.pxParMm / P.uvParMmEeg));
    }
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

describe("longueur de page", () => {
  it("10, 20 et 30 s ; 20 s par défaut ; cycle 10 → 20 → 30 → 10", () => {
    expect(PAGE_DEFAUT_S).toBe(20);
    expect([10, 20, 30].map(estDureePage)).toEqual([true, true, true]);
    expect([0, 15, 40, "20", null].map(estDureePage)).toEqual([false, false, false, false, false]);
    expect(pageSuivante(10)).toBe(20);
    expect(pageSuivante(20)).toBe(30);
    expect(pageSuivante(30)).toBe(10);
  });

  it("base de temps inversement proportionnelle à la page", () => {
    const pxParMm = 3.78;
    const largeur = 860;
    expect(mmParSeconde(largeur, pxParMm, 10) / mmParSeconde(largeur, pxParMm, 20)).toBeCloseTo(2, 9);
    expect(mmParSeconde(largeur, pxParMm, 30)).toBeCloseTo(largeur / pxParMm / 30, 9);
  });
});
