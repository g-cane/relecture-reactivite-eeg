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
  ] as const) {
    test.describe(`${largeur} × ${hauteur}`, () => {
      test.use({ viewport: { width: largeur, height: hauteur }, deviceScaleFactor: 2 });
      test(`pages de 10 s et 30 s, ${largeur} × ${hauteur}`, async ({ page }) => {
        await ouvrirDemo(page);
        await page.screenshot({ path: join(dossier, `lecture_10s_${largeur}x${hauteur}.png`) });
        await page.keyboard.press("p");
        await page.screenshot({ path: join(dossier, `lecture_30s_${largeur}x${hauteur}.png`) });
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
});
