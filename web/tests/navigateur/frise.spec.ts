// Sens de la frise de position et du tracé, dans le vrai écran de lecture (§ 6.3).
// Les appels de dessin des canvas sont relevés (coordonnées CSS, avant la mise à
// l'échelle de l'écran) : on vérifie ce que l'application dessine, dans chaque navigateur.
//   - Frise : −40 s à gauche, +40 s à droite ; « page suivante » (bouton ou →) pousse
//     la barre vers la droite ; première page collée à gauche, dernière collée à droite,
//     en pages de 10 s comme de 30 s ; un clic ouvre la page qui contient l'instant
//     cliqué ; le marqueur est au milieu, à 40 s ; un repère libellé toutes les 10 s.
//   - Tracé : paquet à dents de scie sur T3 (0 avant −1 s, plateau de −1 s à 0, puis
//     rampes croissantes d'une seconde qui retombent à 0) : Fp1–T3 monte de gauche à
//     droite, la première chute est sous le marqueur « Stim ».
import { expect, type Page, test } from "@playwright/test";
import { MOT_DE_PASSE_DEMO, ouvrirDemo, paquetDemo, paquetDentsDeScie } from "./outils";

type Point = [number, number];
interface Dessin {
  chemins: Point[][];
  rects: [number, number, number, number][];
  textes: [string, number, number][];
}

/** Relève, pour chaque canvas, les chemins tracés, les rectangles et les textes de la dernière image. */
async function instrumenter(page: Page): Promise<void> {
  await page.addInitScript(() => {
    type E = { chemins: number[][][]; rects: number[][]; textes: unknown[][]; cour: number[][] };
    const dessins = new Map<HTMLCanvasElement, E>();
    (window as unknown as { __dessins: Map<HTMLCanvasElement, E> }).__dessins = dessins;
    const P = CanvasRenderingContext2D.prototype;
    const etat = (c: HTMLCanvasElement): E => {
      let e = dessins.get(c);
      if (!e) {
        e = { chemins: [], rects: [], textes: [], cour: [] };
        dessins.set(c, e);
      }
      return e;
    };
    const o = {
      setTransform: P.setTransform,
      beginPath: P.beginPath,
      moveTo: P.moveTo,
      lineTo: P.lineTo,
      stroke: P.stroke,
      strokeRect: P.strokeRect,
      fillText: P.fillText,
    };
    // Chaque image commence par setTransform (frise et tracé) : on repart de zéro.
    P.setTransform = function (this: CanvasRenderingContext2D, ...a: unknown[]) {
      const e = etat(this.canvas);
      e.chemins = [];
      e.rects = [];
      e.textes = [];
      return (o.setTransform as (...x: unknown[]) => void).apply(this, a);
    } as typeof P.setTransform;
    P.beginPath = function (this: CanvasRenderingContext2D) {
      etat(this.canvas).cour = [];
      o.beginPath.call(this);
    };
    P.moveTo = function (this: CanvasRenderingContext2D, x: number, y: number) {
      etat(this.canvas).cour.push([x, y]);
      o.moveTo.call(this, x, y);
    };
    P.lineTo = function (this: CanvasRenderingContext2D, x: number, y: number) {
      etat(this.canvas).cour.push([x, y]);
      o.lineTo.call(this, x, y);
    };
    P.stroke = function (this: CanvasRenderingContext2D, ...a: unknown[]) {
      const e = etat(this.canvas);
      e.chemins.push(e.cour.slice());
      (o.stroke as (...x: unknown[]) => void).apply(this, a);
    } as typeof P.stroke;
    P.strokeRect = function (this: CanvasRenderingContext2D, x: number, y: number, w: number, h: number) {
      etat(this.canvas).rects.push([x, y, w, h]);
      o.strokeRect.call(this, x, y, w, h);
    };
    P.fillText = function (this: CanvasRenderingContext2D, t: string, x: number, y: number, m?: number) {
      etat(this.canvas).textes.push([t, x, y]);
      if (m === undefined) o.fillText.call(this, t, x, y);
      else o.fillText.call(this, t, x, y, m);
    };
  });
}

function dessin(page: Page, selecteur: string): Promise<Dessin> {
  return page.evaluate((sel) => {
    const c = document.querySelector(sel) as HTMLCanvasElement;
    const e = (window as unknown as { __dessins: Map<HTMLCanvasElement, Dessin> }).__dessins.get(c);
    if (!e) throw new Error(`aucun dessin relevé pour ${sel}`);
    return { chemins: e.chemins, rects: e.rects, textes: e.textes };
  }, selecteur);
}

/** Frise : barre de la page [gauche ; droite], marqueur, repères (libellé et abscisse), en px CSS. */
async function frise(
  page: Page,
): Promise<{ g: number; d: number; marqueur: number; reperes: { libelle: string; x: number }[] }> {
  const f = await dessin(page, "canvas.frise");
  expect(f.rects).toHaveLength(1);
  const [x, , w] = f.rects[0]!;
  const reperes = f.textes.filter(([t]) => t !== "Position").map(([libelle, xr]) => ({ libelle, x: xr }));
  const marqueur = reperes.find((r) => r.libelle === "Stim")!.x;
  // Un trait vertical sous chaque libellé : les repères et le marqueur.
  const verticaux = f.chemins.filter((c) => c.length === 2 && c[0]![0] === c[1]![0]).map((c) => c[0]![0]);
  expect(verticaux.sort((a, b) => a - b)).toEqual(reperes.map((r) => r.x).sort((a, b) => a - b));
  return { g: x, d: x + w, marqueur, reperes };
}

/** Graduations de l'axe du tracé (« −40 s »…), triées de gauche à droite. */
async function graduations(page: Page): Promise<{ t: number; x: number }[]> {
  const d = await dessin(page, ".zone-trace canvas");
  const axe = d.textes.filter(([t]) => /^−?\d+ s$/.test(t));
  // L'axe est la ligne qui porte le plus de textes en « s » (la barre d'échelle n'en a qu'un).
  const parY = new Map<number, number>();
  for (const [, , y] of axe) parY.set(y, (parY.get(y) ?? 0) + 1);
  const yAxe = [...parY].sort((a, b) => b[1] - a[1])[0]![0];
  return axe
    .filter(([, , y]) => y === yAxe)
    .map(([t, x]) => ({ t: Number(t.replace("−", "-").replace(" s", "")), x }))
    .sort((a, b) => a.x - b.x);
}

test.beforeEach(async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  await instrumenter(page);
});

/** Appuie (bouton ou touche) jusqu'à ce que la barre ne bouge plus ; renvoie les positions successives. */
async function jusquAuBord(page: Page, sens: 1 | -1): Promise<number[]> {
  const positions = [(await frise(page)).g];
  for (let i = 0; i < 12; i++) {
    if (i % 2 === 0) {
      await page.getByRole("button", { name: sens > 0 ? "Page suivante" : "Page précédente" }).click();
    } else {
      await page.keyboard.press(sens > 0 ? "ArrowRight" : "ArrowLeft");
    }
    const g = (await frise(page)).g;
    if (g === positions.at(-1)) return positions;
    positions.push(g);
  }
  throw new Error("la barre n'atteint pas le bord");
}

test("frise : −40 s à gauche, +40 s à droite ; la barre suit la navigation, en 20, 30 et 10 s ; clic", async ({
  page,
}) => {
  await ouvrirDemo(page, MOT_DE_PASSE_DEMO, paquetDemo());
  await page.locator(".zone-trace").click({ position: { x: 5, y: 5 } }); // le clavier vise l'écran de lecture

  // Ouverture : page de 20 s (par défaut) centrée sur le marqueur.
  const f0 = await frise(page);
  expect((f0.g + f0.d) / 2).toBeCloseTo(f0.marqueur, 1);

  // Page suivante : la barre va vers la droite, jusqu'à coller au bord droit (+40 s).
  const versDroite = await jusquAuBord(page, 1);
  expect(versDroite.length).toBeGreaterThan(2);
  for (let i = 1; i < versDroite.length; i++) expect(versDroite[i]!).toBeGreaterThan(versDroite[i - 1]!);
  const R = (await frise(page)).d;
  expect((await graduations(page)).at(-1)).toMatchObject({ t: 40 }); // le tracé finit à +40 s

  // Page précédente : la barre revient vers la gauche, jusqu'à coller au bord gauche (−40 s).
  const versGauche = await jusquAuBord(page, -1);
  for (let i = 1; i < versGauche.length; i++) expect(versGauche[i]!).toBeLessThan(versGauche[i - 1]!);
  const fG = await frise(page);
  const L = fG.g;
  const g0 = await graduations(page);
  expect(g0[0]).toMatchObject({ t: -40 }); // le tracé commence à −40 s, à gauche
  for (let i = 1; i < g0.length; i++) expect(g0[i]!.t).toBeGreaterThan(g0[i - 1]!.t); // le temps croît vers la droite

  // Échelle de la frise : 80 s de L à R ; le marqueur est au milieu (40 s) ; barre = 20/80.
  expect(R).toBeGreaterThan(L);
  expect(fG.marqueur).toBeCloseTo(L + (R - L) / 2, 1);
  expect(fG.d - fG.g).toBeCloseTo(((R - L) * 20) / 80, 1);
  const tDe = (x: number) => -40 + (80 * (x - L)) / (R - L);

  // Repères toutes les 10 s : −40 s au bord gauche, +40 s au bord droit, Stim au milieu.
  const libelles = ["−40 s", "−30 s", "−20 s", "−10 s", "Stim", "+10 s", "+20 s", "+30 s", "+40 s"];
  expect(fG.reperes.map((r) => r.libelle)).toEqual(libelles);
  fG.reperes.forEach((r, i) => expect(r.x).toBeCloseTo(L + (i / 8) * (R - L), 1));

  // Clic sur la frise : la page ouverte contient l'instant cliqué.
  for (const t of [25, -12, 3, 38.5, -39.5]) {
    await page.locator("canvas.frise").click({ position: { x: L + ((t + 40) / 80) * (R - L), y: 12 } });
    const f = await frise(page);
    expect(tDe(f.g)).toBeLessThanOrEqual(t + 0.05);
    expect(tDe(f.d)).toBeGreaterThanOrEqual(t - 0.05);
    const axe = await graduations(page);
    expect(axe[0]!.t).toBeGreaterThanOrEqual(Math.round(tDe(f.g)) - 1);
    expect(axe.at(-1)!.t).toBeLessThanOrEqual(Math.round(tDe(f.d)) + 1);
  }

  // Pages de 30 s : mêmes règles.
  await page.keyboard.press("p");
  await page.keyboard.press("Home");
  const f30 = await frise(page);
  expect(f30.d - f30.g).toBeCloseTo(((R - L) * 30) / 80, 1);
  expect((f30.g + f30.d) / 2).toBeCloseTo(f30.marqueur, 1);
  const droite30 = await jusquAuBord(page, 1);
  for (let i = 1; i < droite30.length; i++) expect(droite30[i]!).toBeGreaterThan(droite30[i - 1]!);
  expect((await frise(page)).d).toBeCloseTo(R, 1);
  const gauche30 = await jusquAuBord(page, -1);
  for (let i = 1; i < gauche30.length; i++) expect(gauche30[i]!).toBeLessThan(gauche30[i - 1]!);
  expect((await frise(page)).g).toBeCloseTo(L, 1);
  expect((await graduations(page))[0]).toMatchObject({ t: -40 });

  // P encore : pages de 10 s, mêmes règles.
  await page.keyboard.press("p");
  await page.keyboard.press("Home");
  const f10 = await frise(page);
  expect(f10.d - f10.g).toBeCloseTo(((R - L) * 10) / 80, 1);
  expect((f10.g + f10.d) / 2).toBeCloseTo(f10.marqueur, 1);
  const droite10 = await jusquAuBord(page, 1);
  for (let i = 1; i < droite10.length; i++) expect(droite10[i]!).toBeGreaterThan(droite10[i - 1]!);
  expect((await frise(page)).d).toBeCloseTo(R, 1);
});

test("tracé : dents de scie sur T3, Fp1–T3 monte de gauche à droite, première chute sous le marqueur", async ({
  page,
}) => {
  await ouvrirDemo(page, MOT_DE_PASSE_DEMO, paquetDentsDeScie());
  const d = await dessin(page, ".zone-trace canvas");
  // Les traces sont dessinées de haut en bas : Fp1–T3 est le premier long chemin.
  const trace = d.chemins.find((c) => c.length > 1000)!;
  const stim = d.textes.find(([t]) => t === "Stim")!;
  const xStim = stim[1];
  const x = trace.map((p) => p[0]);
  const y = trace.map((p) => p[1]);
  for (let k = 1; k < x.length; k++) expect(x[k]!).toBeGreaterThan(x[k - 1]!);
  const axe = await graduations(page);
  const pxParS = (axe.at(-1)!.x - axe[0]!.x) / (axe.at(-1)!.t - axe[0]!.t);
  // Sauts : variation de plus de 5 px sur 4 échantillons (le motif fait 60 µV ≈ 22 px).
  const sauts: { x: number; sens: number }[] = [];
  for (let k = 0; k + 4 < y.length; k++) {
    const dy = y[k + 4]! - y[k]!;
    if (Math.abs(dy) > 8 && (sauts.length === 0 || x[k]! - sauts.at(-1)!.x > 20)) {
      let m = k;
      for (let i = k; i < k + 4; i++) if (Math.abs(y[i + 1]! - y[i]!) > Math.abs(y[m + 1]! - y[m]!)) m = i;
      sauts.push({ x: (x[m]! + x[m + 1]!) / 2, sens: Math.sign(dy) });
    }
  }
  const montees = sauts.filter((s) => s.sens < 0); // y diminue : le tracé monte
  const chutes = sauts.filter((s) => s.sens > 0);
  expect(montees).toHaveLength(1);
  expect(Math.abs(montees[0]!.x - (xStim - pxParS))).toBeLessThan(3); // montée brutale à −1 s
  // Page de 20 s centrée : une chute par seconde de 0 à +9 s (celle de +10 s tombe au bord).
  const tChutes = chutes.map((s) => Math.round((s.x - xStim) / pxParS) + 0);
  expect(tChutes.filter((t) => t < 10)).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);
  expect(Math.abs(chutes[0]!.x - xStim)).toBeLessThan(2); // première chute sous le marqueur
  for (let t = 0; t < 4; t++) {
    const i1 = x.findIndex((v) => v >= xStim + (t + 0.2) * pxParS);
    const i2 = x.findIndex((v) => v >= xStim + (t + 0.8) * pxParS);
    expect(y[i2]!).toBeLessThan(y[i1]! - 3); // rampe : le tracé monte de gauche à droite
  }
  // Le marqueur de la frise est à 40 s de son bord gauche, sur 80 s.
  await page.keyboard.press("Home");
  const f = await frise(page);
  expect(f.marqueur - f.g).toBeCloseTo((f.d - f.g) / 2, 1);
});
