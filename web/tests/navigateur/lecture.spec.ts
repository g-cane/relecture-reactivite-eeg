// Écran de lecture (§ 6.3), étape 1 de J4 : ouverture du paquet démo, tracé,
// navigation au clavier et à la souris, réglages, aucun réseau.
import { expect, type Page, test } from "@playwright/test";
import { ouvrirDemo, surveillerReseau } from "./outils";

async function canvasNonVide(page: Page): Promise<number> {
  return page.locator(".zone-trace canvas").evaluate((c: HTMLCanvasElement) => {
    const ctx = c.getContext("2d") as CanvasRenderingContext2D;
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    let sombres = 0;
    for (let i = 0; i < d.length; i += 4) if ((d[i] as number) < 80) sombres++;
    return sombres;
  });
}

test.use({ viewport: { width: 1920, height: 1080 } });

test("le paquet démo s'ouvre et le tracé s'affiche, sans aucune requête externe", async ({ page }) => {
  const sorties = surveillerReseau(page);
  await ouvrirDemo(page);
  await expect(page.locator(".entete .position")).toHaveText("Phase 1 — entraînement — segment 1/2");
  expect(await canvasNonVide(page)).toBeGreaterThan(5000);
  await expect(page.locator(".base-temps")).toContainText("mm/s");
  await expect(page.getByLabel("Sensibilité EEG")).toHaveValue("10");
  await expect(page.locator(".bouton-filtres")).toHaveText("Filtres : 0,5–70 Hz · 50 Hz ▾");
  await expect(page.locator(".bouton-filtres")).not.toHaveClass(/modifie/);
  await expect(page.locator(".bouton-page")).toHaveText("20 s");
  // 1920 px : pas de bandeau de largeur.
  await expect(page.locator(".bandeau-largeur")).toBeHidden();
  await expect(page.locator(".panneau-cotation")).toContainText("Réactivité EEG à la stimulation marquée ?");
  expect(sorties).toEqual([]);
});

test("un mauvais mot de passe est refusé avec un message", async ({ page }) => {
  await page.goto("/");
  await page.locator("#fichier-paquet").setInputFiles((await import("./outils")).paquetDemo());
  await page.locator("#mot-de-passe").fill("ABCD-EFGH-JKLM-NPQR");
  await page.getByRole("button", { name: "Ouvrir" }).click();
  await expect(page.locator(".ouverture .message")).toHaveText("Mot de passe incorrect.");
});

test("navigation et réglages au clavier, sans effet sur la page du navigateur", async ({ page }) => {
  await ouvrirDemo(page);
  const base = page.locator(".base-temps");
  // Cycle 20 → 30 → 10 → 20 s ; la base de temps change à chaque fois.
  const bases = [await base.textContent()];
  for (const [touche, attendu] of [["p", "30 s"], ["P", "10 s"], ["p", "20 s"]] as const) {
    await page.keyboard.press(touche);
    await expect(page.locator(".bouton-page")).toHaveText(attendu);
    bases.push(await base.textContent());
  }
  expect(new Set(bases.slice(0, 3)).size).toBe(3);
  expect(bases[3]).toBe(bases[0]);
  await page.keyboard.press("ArrowUp");
  await expect(page.getByLabel("Sensibilité EEG")).toHaveValue("7");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await expect(page.getByLabel("Sensibilité EEG")).toHaveValue("15");
  const image = () =>
    page.locator(".zone-trace canvas").evaluate((c: HTMLCanvasElement) => c.toDataURL());
  const image0 = await image();
  await page.keyboard.press("ArrowRight");
  expect(await image()).not.toBe(image0);
  await page.keyboard.press("Home");
  expect(await image()).toBe(image0);
  // Bornes : 20 pages vers la gauche ne vont pas au-delà de −40 s.
  for (let i = 0; i < 20; i++) await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("Shift+ArrowRight");
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
});

test("navigation et réglages à la souris", async ({ page }) => {
  await ouvrirDemo(page);
  await page.getByRole("button", { name: "Agrandir les tracés" }).click();
  await expect(page.getByLabel("Sensibilité EEG")).toHaveValue("7");
  await page.getByLabel("Sensibilité EEG").selectOption("20");
  await expect(page.getByLabel("Sensibilité EEG")).toHaveValue("20");
  await page.getByRole("button", { name: /^Filtres/ }).click();
  await page.getByLabel("Passe-bas").selectOption("35");
  await expect(page.locator(".bouton-filtres")).toHaveText("Filtres : 0,5–35 Hz · 50 Hz ▾");
  await expect(page.locator(".bouton-filtres")).toHaveClass(/modifie/);
  await page.getByLabel("Passe-bas").selectOption("70");
  await expect(page.locator(".bouton-filtres")).not.toHaveClass(/modifie/);
  await page.getByRole("button", { name: /Page suivante/ }).click();
  await page.getByRole("button", { name: "Recentrer" }).click();
  await page.locator(".bouton-page").click();
  await expect(page.locator(".bouton-page")).toHaveText("30 s");
});

test.describe("zone de tracé étroite", () => {
  test.use({ viewport: { width: 1200, height: 800 } });
  test("un avertissement non bloquant s'affiche sous 300 mm de tracé, pas au-delà", async ({ page }) => {
    await ouvrirDemo(page);
    const bandeau = page.locator(".bandeau-largeur");
    await expect(bandeau).toBeVisible();
    await expect(bandeau).toContainText(/^Zone de tracé étroite \(\d+,\d cm\) : en page de 20 s, la base de temps est de \d+,\d mm\/s\./);
    // Non bloquant : la lecture continue.
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("o");
    await expect(page.locator(".cotation .choix", { hasText: "Oui" }).first()).toHaveAttribute("aria-pressed", "true");
    // Calibration proposée (96 px par pouce) : à 1920 px, le tracé dépasse 300 mm.
    await page.setViewportSize({ width: 1920, height: 800 });
    await expect(bandeau).toBeHidden();
  });
});
