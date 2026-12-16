// Outils communs aux tests en navigateur.
import { join } from "node:path";
import { expect, type Page } from "@playwright/test";

export const MOT_DE_PASSE_DEMO = "ESSA-RELE-CTUR-DEMX";
export const ORIGINE = "127.0.0.1:5180";

export const paquetDemo = () => join(process.env.RELEC_DEMO_DIR as string, "paquet_demo.relec");

/** Collecte les requêtes qui sortent de l'origine du site. */
export function surveillerReseau(page: Page): string[] {
  const sorties: string[] = [];
  page.on("request", (r) => {
    const url = new URL(r.url());
    // data: reste dans la page ; une URL blob: a pour origine celle qui l'a créée.
    const locale =
      url.protocol === "data:" ||
      (url.protocol === "http:" && url.host === ORIGINE) ||
      (url.protocol === "blob:" && url.origin === `http://${ORIGINE}`);
    if (!locale) sorties.push(r.url());
  });
  return sorties;
}

/** Ouvre le paquet démo, valide la calibration proposée et attend l'écran de lecture. */
export async function ouvrirDemo(page: Page, motDePasse = MOT_DE_PASSE_DEMO): Promise<void> {
  await page.goto("/");
  await page.locator("#fichier-paquet").setInputFiles(paquetDemo());
  await page.locator("#mot-de-passe").fill(motDePasse);
  await page.getByRole("button", { name: "Ouvrir" }).click();
  await page.getByRole("button", { name: "Valider la calibration" }).click();
  await expect(page.locator(".zone-trace canvas")).toBeVisible();
}
