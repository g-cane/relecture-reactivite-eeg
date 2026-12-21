// Bandeau de largeur fondé sur la taille physique du tracé (§ 6.1) : largeur en mm =
// largeur en px CSS / px par mm de la calibration, seuil `largeur_trace_min_mm`
// (300 mm) ; fermeture par « J'ai compris », retour à la session suivante ; journal en
// entiers. Changement de zoom : recalibration exigée avant toute lecture, puis
// sensibilité et base de temps justes.
import { expect, type Page, test } from "@playwright/test";
import { entreesStockees, MOT_DE_PASSE_DEMO, ouvrirDemo, paquetDemo } from "./outils";

const CARTE_MM = 85.6;
const SEUIL_MM = 300;

interface Mesure {
  largeur_trace_px: number;
  largeur_trace_dixiemes_mm: number;
  mm_par_s_milliemes: number;
}

const details = async (page: Page, type: string) =>
  (await entreesStockees(page)).filter((e) => e.type === type).map((e) => e.details);

const fr = (x: number) => x.toFixed(1).replace(".", ",");

/** Texte attendu du bandeau, recalculé à partir du journal (largeur en px, page, mm/s). */
function texteAttendu(m: Mesure, pxParMm: number, pageS: number): string {
  return (
    `Zone de tracé étroite (${fr(m.largeur_trace_px / pxParMm / 10)} cm) : en page de ${pageS} s, ` +
    `la base de temps est de ${fr(m.largeur_trace_px / pxParMm / pageS)} mm/s. Si possible, ` +
    "utilisez un écran plus grand (22 pouces ou plus). Sinon, agrandissez la fenêtre au maximum. " +
    "Vous pouvez aussi réduire le zoom du navigateur (Ctrl et −) pour gagner un peu de place : " +
    "l'outil vous fera alors refaire la calibration."
  );
}

/** Vérifie la mesure journalisée : entiers, et largeur physique cohérente avec la calibration. */
function verifierMesure(m: Mesure, pxParMm: number, pageS: number): void {
  for (const v of [m.largeur_trace_px, m.largeur_trace_dixiemes_mm, m.mm_par_s_milliemes]) {
    expect(Number.isSafeInteger(v)).toBe(true);
  }
  expect(m.largeur_trace_dixiemes_mm).toBe(Math.round((m.largeur_trace_px / pxParMm) * 10));
  expect(m.mm_par_s_milliemes).toBe(Math.round((m.largeur_trace_px / pxParMm / pageS) * 1000));
}

// Trois écrans : [nom, fenêtre (px CSS), devicePixelRatio, rectangle de calibration (px CSS),
// largeur physique attendue du tracé (mm), bandeau attendu].
const ECRANS = [
  ["portable de 14 pouces à 150 %", 1280, 1.5, 365.5, 200, true],
  ["fenêtre de 1272 px à 100 %", 1272, 1, 293.5, 250, true],
  ["écran de 24 pouces", 1920, 1, 310, 420, false],
] as const;

for (const [nom, largeur, dpr, carte, mmAttendus, bandeauAttendu] of ECRANS) {
  test.describe(`${nom} : tracé d'environ ${mmAttendus} mm`, () => {
    test.use({ viewport: { width: largeur, height: 900 }, deviceScaleFactor: dpr });
    test(`bandeau ${bandeauAttendu ? "affiché" : "absent"}`, async ({ page }) => {
      await ouvrirDemo(page, MOT_DE_PASSE_DEMO, paquetDemo(), "DEMO", carte);
      expect(await page.evaluate(() => window.devicePixelRatio)).toBe(dpr);
      const pxParMm = carte / CARTE_MM;
      const aff = (await details(page, "affichage"))[0] as unknown as Mesure;
      verifierMesure(aff, pxParMm, 20);
      expect(aff.largeur_trace_dixiemes_mm / 10).toBeGreaterThan(mmAttendus - 12);
      expect(aff.largeur_trace_dixiemes_mm / 10).toBeLessThan(mmAttendus + 12);
      const bandeau = page.locator(".bandeau-largeur");
      if (!bandeauAttendu) {
        expect(aff.largeur_trace_dixiemes_mm).toBeGreaterThanOrEqual(SEUIL_MM * 10);
        await expect(bandeau).toBeHidden();
        expect(await details(page, "bandeau_largeur")).toEqual([]);
        return;
      }
      expect(aff.largeur_trace_dixiemes_mm).toBeLessThan(SEUIL_MM * 10);
      await expect(bandeau).toBeVisible();
      await expect(bandeau).toHaveAttribute("role", "status");
      const texte = bandeau.locator(".texte-bandeau-largeur");
      await expect(texte).toHaveText(texteAttendu(aff, pxParMm, 20));
      await expect(bandeau.getByRole("button", { name: "J'ai compris" })).toBeVisible();
      await expect(bandeau).not.toContainText("F11");
      expect(await details(page, "bandeau_largeur")).toEqual([
        {
          evenement: "affiche",
          largeur_fenetre_px: largeur,
          page_s: 20,
          largeur_trace_px: aff.largeur_trace_px,
          largeur_trace_dixiemes_mm: aff.largeur_trace_dixiemes_mm,
          mm_par_s_milliemes: aff.mm_par_s_milliemes,
        },
      ]);
      // La page change : le texte suit.
      await page.keyboard.press("p");
      const lp = (await details(page, "longueur_page"))[0] as unknown as Mesure;
      verifierMesure(lp, pxParMm, 30);
      await expect(texte).toHaveText(texteAttendu(lp, pxParMm, 30));
    });
  });
}

test.describe("fermeture du bandeau", () => {
  test.use({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1.5 });
  test("« J'ai compris » ferme le bandeau pour la session ; il revient à la suivante ; tout est journalisé", async ({
    page,
  }) => {
    await ouvrirDemo(page, MOT_DE_PASSE_DEMO, paquetDemo(), "DEMO", 365.5);
    const bandeau = page.locator(".bandeau-largeur");
    await expect(bandeau).toBeVisible();
    await bandeau.getByRole("button", { name: "J'ai compris" }).click();
    await expect(bandeau).toBeHidden();
    // Fermé pour la session : ni au changement de page, ni au segment suivant.
    await page.keyboard.press("p");
    await page.keyboard.press("n");
    await page.keyboard.press("Enter");
    await expect(page.locator(".entete .position")).toHaveText("Phase 1 — entraînement — segment 2/2");
    await expect(bandeau).toBeHidden();
    const avant = (await entreesStockees(page)).filter((e) => e.type === "bandeau_largeur");
    expect(avant.map((e) => e.details.evenement)).toEqual(["affiche", "ferme"]);
    expect(avant[1]?.details).toMatchObject({ largeur_fenetre_px: 1280, page_s: 20 });
    expect(avant[1]?.details.largeur_trace_dixiemes_mm as number).toBeLessThan(SEUIL_MM * 10);

    // Session suivante (navigateur rouvert) : le bandeau revient.
    await page.reload();
    await page.locator("#fichier-paquet").setInputFiles(paquetDemo());
    await page.locator("#mot-de-passe").fill(MOT_DE_PASSE_DEMO);
    await page.getByRole("button", { name: "Ouvrir" }).click();
    await expect(page.locator(".zone-trace canvas")).toBeVisible();
    await expect(bandeau).toBeVisible();
    const apres = (await entreesStockees(page)).filter((e) => e.type === "bandeau_largeur");
    expect(apres.map((e) => e.details.evenement)).toEqual(["affiche", "ferme", "affiche"]);
    expect(apres[2]?.session).not.toBe(apres[0]?.session);
  });
});

test.describe("changement de zoom", () => {
  test.use({ viewport: { width: 1920, height: 1000 }, deviceScaleFactor: 1 });
  test("recalibration exigée avant toute lecture ; sensibilité et base de temps justes ensuite", async ({
    page,
    browserName,
  }) => {
    test.skip(browserName !== "chromium", "devicePixelRatio modifiable en cours de page dans Chromium seulement");
    // Barre d'échelle (50 µV sur 1 s) : hauteur et largeur en px CSS, relevées sur le canvas.
    await page.addInitScript(() => {
      const w = window as unknown as { __barres: { h: number; l: number }[] };
      w.__barres = [];
      const proto = CanvasRenderingContext2D.prototype;
      const lignes: [number, number][] = [];
      const lineTo = proto.lineTo;
      proto.lineTo = function (x: number, y: number) {
        lignes.push([x, y]);
        if (lignes.length > 4) lignes.shift();
        return lineTo.call(this, x, y);
      };
      const fillText = proto.fillText;
      proto.fillText = function (t: string, x: number, y: number, ...r: [number?]) {
        // Barre : lineTo(xb, yb) puis lineTo(xb + l, yb) ; libellé « 50 µV » en (xb − 5, yb − h/2).
        const [a, b] = lignes.slice(-2);
        if (t === "50 µV" && a && b) w.__barres.push({ h: 2 * (a[1] - y), l: b[0] - a[0] });
        return fillText.call(this, t, x, y, ...(r as []));
      };
    });
    const barre = () =>
      page.evaluate(() => (window as unknown as { __barres: { h: number; l: number }[] }).__barres.at(-1) ?? null);

    await ouvrirDemo(page, MOT_DE_PASSE_DEMO, paquetDemo(), "DEMO", 323.5);
    const pxAvant = 323.5 / CARTE_MM;
    await page.keyboard.press("ArrowRight");
    const navigation = (await details(page, "navigation")).at(-1) as { debut_ms: number };
    const b1 = await barre();
    // 10 µV/mm : 50 µV = 5 mm ; 1 s en page de 20 s.
    expect((b1?.h ?? 0) / pxAvant).toBeCloseTo(5, 3);
    const largeurAvant = ((await details(page, "affichage"))[0] as unknown as Mesure).largeur_trace_px;

    // Zoom : devicePixelRatio de 1 à 1,25.
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Emulation.setDeviceMetricsOverride", {
      width: 1920,
      height: 1000,
      deviceScaleFactor: 1.25,
      mobile: false,
    });
    await expect.poll(() => page.evaluate(() => window.devicePixelRatio)).toBe(1.25);
    await expect(page.getByRole("heading", { name: "Calibration de l'écran" })).toBeVisible();
    await expect(page.locator(".motif-calibration")).toHaveText(
      "Le zoom du navigateur a changé : refaites la calibration avant de continuer la lecture.",
    );
    // Aucune lecture : ni tracé, ni cotation au clavier.
    await expect(page.locator(".zone-trace")).toHaveCount(0);
    await page.keyboard.press("n");
    await page.keyboard.press("Enter");
    expect(await details(page, "validation")).toEqual([]);
    expect(await details(page, "zoom_modifie")).toEqual([{ device_pixel_ratio_milliemes: 1250 }]);
    // Le rectangle part de l'ancienne calibration ramenée au nouveau zoom : 323,5 / 1,25.
    await expect(page.getByLabel("Largeur du rectangle")).toHaveValue("259");

    // Recalibration (même carte : 258,8 px CSS), puis reprise à la même page.
    await page.getByLabel("Largeur du rectangle").fill("259");
    await page.getByRole("button", { name: "Valider la calibration" }).click();
    await expect(page.locator(".zone-trace canvas")).toBeVisible();
    const calibrations = await details(page, "calibration");
    expect(calibrations.at(-1)).toMatchObject({ largeur_carte_centiemes_px: 25900, device_pixel_ratio_milliemes: 1250 });
    expect(await details(page, "affichage")).toHaveLength(1);
    const pxApres = 259 / CARTE_MM;

    // Même page qu'avant le zoom : la page suivante avance de 20 s depuis là.
    await page.keyboard.press("ArrowRight");
    expect(((await details(page, "navigation")).at(-1) as { debut_ms: number }).debut_ms).toBe(
      Math.min(navigation.debut_ms + 20_000, 20_000),
    );
    // Sensibilité : 50 µV font toujours 5 mm ; base de temps : 1 s = largeur / page.
    const b2 = await barre();
    expect((b2?.h ?? 0) / pxApres).toBeCloseTo(5, 3);
    await page.keyboard.press("p");
    const lp = (await details(page, "longueur_page")).at(-1) as unknown as Mesure;
    verifierMesure(lp, pxApres, 30);
    const b3 = await barre();
    expect((b3?.l ?? 0) / pxApres).toBeCloseTo(lp.largeur_trace_px / pxApres / 30, 3);
    // Le tracé garde sa largeur en px CSS (seule la densité de l'écran a changé) : en mm, il
    // suit la nouvelle calibration.
    expect(lp.largeur_trace_px).toBe(largeurAvant);
    expect(lp.largeur_trace_dixiemes_mm).toBe(Math.round((largeurAvant / pxApres) * 10));
  });
});

test.describe("changement de zoom hors de la lecture", () => {
  test.use({ viewport: { width: 1920, height: 1000 }, deviceScaleFactor: 1 });
  test("sur l'écran de fin de bloc : la calibration est exigée avant le segment suivant", async ({
    page,
    browserName,
  }) => {
    test.skip(browserName !== "chromium", "devicePixelRatio modifiable en cours de page dans Chromium seulement");
    await ouvrirDemo(page);
    for (const suivant of ["Phase 1 — entraînement — segment 2/2", null]) {
      await page.keyboard.press("n");
      await page.keyboard.press("Enter");
      if (suivant) await expect(page.locator(".entete .position")).toHaveText(suivant);
    }
    await expect(page.getByRole("heading", { name: "Entraînement terminé" })).toBeVisible();
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Emulation.setDeviceMetricsOverride", {
      width: 1920,
      height: 1000,
      deviceScaleFactor: 0.8,
      mobile: false,
    });
    await expect.poll(async () => (await details(page, "zoom_modifie")).length).toBe(1);
    // Rien n'interrompt l'écran de fin de bloc ; la calibration vient avant le segment.
    await expect(page.getByRole("heading", { name: "Entraînement terminé" })).toBeVisible();
    await page.getByRole("button", { name: "Continuer" }).click();
    await expect(page.getByRole("heading", { name: "Calibration de l'écran" })).toBeVisible();
    await expect(page.locator(".zone-trace")).toHaveCount(0);
    const nAffichages = (await details(page, "affichage")).length;
    await page.getByRole("button", { name: "Valider la calibration" }).click();
    await expect(page.locator(".zone-trace canvas")).toBeVisible();
    expect((await details(page, "calibration")).at(-1)).toMatchObject({ device_pixel_ratio_milliemes: 800 });
    await expect.poll(async () => (await details(page, "affichage")).length).toBe(nAffichages + 1);
  });
});
