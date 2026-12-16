// Captures de l'écran de lecture sur le paquet démo (synthétique), pour validation
// visuelle. Lancées seulement si CAPTURES désigne un dossier (hors du dépôt).
import { join } from "node:path";
import { test } from "@playwright/test";
import { ouvrirDemo } from "./outils";

const dossier = process.env.CAPTURES;

for (const [largeur, hauteur] of [
  [1920, 1080],
  [1366, 768],
] as const) {
  test.describe(`${largeur} × ${hauteur}`, () => {
    test.use({ viewport: { width: largeur, height: hauteur }, deviceScaleFactor: 2 });
    test(`captures ${largeur} × ${hauteur}`, async ({ page }, info) => {
      test.skip(!dossier || info.project.name !== "chromium", "captures à la demande");
      await ouvrirDemo(page);
      await page.screenshot({ path: join(dossier as string, `lecture_10s_${largeur}x${hauteur}.png`) });
      await page.keyboard.press("p");
      await page.screenshot({ path: join(dossier as string, `lecture_30s_${largeur}x${hauteur}.png`) });
    });
  });
}
