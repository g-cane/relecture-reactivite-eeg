// Captures de l'écran de lecture sur le paquet démo (synthétique), pour validation
// visuelle. Lancées seulement si CAPTURES désigne un dossier (hors du dépôt).
import { join } from "node:path";
import { test } from "@playwright/test";
import { ouvrirDemo } from "./outils";

const dossier = process.env.CAPTURES as string;

test.describe("captures", () => {
  test.skip(({ browserName }) => !dossier || browserName !== "chromium", "captures à la demande");

  for (const [largeur, hauteur] of [
    [1920, 1080],
    [1366, 768],
    [1272, 900],
  ] as const) {
    test.describe(`${largeur} × ${hauteur}`, () => {
      test.use({ viewport: { width: largeur, height: hauteur }, deviceScaleFactor: 2 });
      test(`pages de 20, 30 et 10 s, ${largeur} × ${hauteur}`, async ({ page }) => {
        await ouvrirDemo(page);
        for (const s of [20, 30, 10]) {
          await page.screenshot({ path: join(dossier, `lecture_${s}s_${largeur}x${hauteur}.png`) });
          await page.keyboard.press("p");
        }
      });
    });
  }

  test.describe("cotation 1366 × 768", () => {
    test.use({ viewport: { width: 1366, height: 768 }, deviceScaleFactor: 2 });
    test("états du panneau", async ({ page }) => {
      await ouvrirDemo(page);
      await page.keyboard.press("o");
      await page.keyboard.press("a");
      await page.keyboard.press("t");
      await page.screenshot({ path: join(dossier, "a_oui_acceleration_artefact.png") });
      await page.keyboard.press("t");
      await page.keyboard.press("n");
      await page.screenshot({ path: join(dossier, "b_non_types_grises.png") });
      await page.keyboard.press("o");
      await page.keyboard.press("Enter");
      await page.screenshot({ path: join(dossier, "c_cotation_incomplete.png") });
    });
  });

  test.describe("portable de 14 pouces à 150 %", () => {
    test.use({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1.5 });
    test("bandeau de zone de tracé étroite", async ({ page }) => {
      await ouvrirDemo(page, undefined, undefined, undefined, 365.5);
      await page.screenshot({ path: join(dossier, "f_bandeau_largeur_1280_dpr1,5.png") });
    });
  });

  test.describe("filtres 1920 × 1080", () => {
    test.use({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 2 });
    test("bouton des filtres, menu ouvert puis réglage modifié", async ({ page }) => {
      await ouvrirDemo(page);
      await page.keyboard.press("f");
      await page.screenshot({ path: join(dossier, "d_filtres_menu.png") });
      await page.getByLabel("Passe-bas").selectOption("30");
      await page.keyboard.press("f");
      await page.screenshot({ path: join(dossier, "e_filtres_modifies.png") });
    });
  });
});
