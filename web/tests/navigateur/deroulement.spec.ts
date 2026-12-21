// Cotation et déroulement (§ 6.4, § 6.5) : clavier seul (AZERTY et QWERTY), souris
// seule, réouverture de la dernière cotation, fins de bloc, pause.
import { expect, type Page, test } from "@playwright/test";
import { ouvrirDemo, surveillerReseau } from "./outils";

test.use({ viewport: { width: 1366, height: 768 } });

const position = (page: Page) => page.locator(".entete .position");
const presse = (page: Page, nom: string) =>
  page.locator(".cotation .choix", { hasText: nom }).first();

/** Touche telle qu'un clavier physique la produit : caractère (key) et position (code). */
async function touche(page: Page, key: string, code: string, ctrl = false): Promise<void> {
  await page.evaluate(
    ([k, c, ct]) => {
      const cible = document.activeElement ?? document.body;
      cible.dispatchEvent(
        new KeyboardEvent("keydown", { key: k, code: c, ctrlKey: ct, bubbles: true, cancelable: true }),
      );
    },
    [key, code, ctrl] as const,
  );
}

const AZERTY = { a: "KeyQ", z: "KeyW", o: "KeyO", n: "KeyN", i: "KeyI", t: "KeyT", r: "KeyR", s: "KeyS", x: "KeyX" };
const QWERTY = { a: "KeyA", z: "KeyZ", o: "KeyO", n: "KeyN", i: "KeyI", t: "KeyT", r: "KeyR", s: "KeyS", x: "KeyX" };

for (const [nom, disposition] of [
  ["AZERTY", AZERTY],
  ["QWERTY", QWERTY],
] as const) {
  test(`parcours au clavier seul (${nom})`, async ({ page }) => {
    const sorties = surveillerReseau(page);
    await ouvrirDemo(page);
    await expect(position(page)).toHaveText("Phase 1 — entraînement — segment 1/2");
    await touche(page, "o", disposition.o);
    await touche(page, "a", disposition.a);
    await touche(page, "t", disposition.t);
    await expect(presse(page, "Accélération")).toHaveAttribute("aria-pressed", "true");
    await expect(presse(page, "Artefact")).toHaveAttribute("aria-pressed", "true");
    await touche(page, "Enter", "Enter");
    await expect(position(page)).toHaveText("Phase 1 — entraînement — segment 2/2");
    await expect(presse(page, "Oui")).toHaveAttribute("aria-pressed", "false");

    // Ctrl+Z rouvre la précédente, avec sa cotation, une seule fois.
    await touche(page, "z", disposition.z, true);
    await expect(position(page)).toHaveText("Phase 1 — entraînement — segment 1/2");
    await expect(presse(page, "Oui")).toHaveAttribute("aria-pressed", "true");
    await expect(presse(page, "Accélération")).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator(".cotation .rouvrir")).toBeDisabled();
    await touche(page, "r", disposition.r);
    await touche(page, "Enter", "Enter");
    await expect(position(page)).toHaveText("Phase 1 — entraînement — segment 2/2");
    await expect(page.locator(".cotation .rouvrir")).toBeDisabled();
    await touche(page, "z", disposition.z, true);
    await expect(position(page)).toHaveText("Phase 1 — entraînement — segment 2/2");

    // Fin du bloc d'entraînement, puis plus de réouverture possible.
    await touche(page, "n", disposition.n);
    await touche(page, "Enter", "Enter");
    await expect(page.locator(".fin-bloc h1")).toHaveText("Entraînement terminé");
    await page.keyboard.press("Enter"); // « Continuer » a le focus
    await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 1/3");
    await expect(page.locator(".entete .compteur")).toHaveText("3 / 8");
    await touche(page, "z", disposition.z, true);
    await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 1/3");

    // « Autre » : les lettres tapées dans le champ écrivent, sans déclencher de raccourci.
    await touche(page, "o", disposition.o);
    await touche(page, "x", disposition.x);
    await expect(page.locator(".autre-texte")).toBeFocused();
    await page.keyboard.type("rasoir tonique");
    await expect(presse(page, "Ralentissement")).toHaveAttribute("aria-pressed", "false");
    await expect(presse(page, "Artefact")).toHaveAttribute("aria-pressed", "false");
    await page.keyboard.press("Enter");
    await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 2/3");

    // Une cotation incomplète est refusée avec un message.
    await touche(page, "Enter", "Enter");
    await expect(page.locator(".cotation .message")).toContainText("Cotation incomplète");
    await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 2/3");
    expect(await page.evaluate(() => window.scrollY)).toBe(0);
    expect(sorties).toEqual([]);
  });
}

test("parcours à la souris seule", async ({ page }) => {
  await ouvrirDemo(page);
  await presse(page, "Oui").click();
  await presse(page, "SIRPIDs").click();
  await page.getByRole("button", { name: /^Valider/ }).click();
  await presse(page, "Ininterprétable").click();
  await expect(presse(page, "SIRPIDs")).toBeDisabled();
  await presse(page, "Artefact").click();
  await page.getByRole("button", { name: /^Valider/ }).click();
  await expect(page.locator(".fin-bloc h1")).toHaveText("Entraînement terminé");
  await page.getByRole("button", { name: "Continuer" }).click();
  await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 1/3");
  for (let k = 0; k < 3; k++) {
    await presse(page, "Non").click();
    await page.getByRole("button", { name: /^Valider/ }).click();
  }
  await expect(page.locator(".fin-bloc h1")).toHaveText("Bloc 1/2 terminé");
  await page.getByRole("button", { name: "Quitter" }).click();
  await expect(page.locator(".fin-bloc h1")).toHaveText("À bientôt");
});

test("pause : tracé masqué, puis retour à la même page avec les mêmes réglages", async ({ page }) => {
  await ouvrirDemo(page);
  await page.keyboard.press("p");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Shift+ArrowRight");
  const image = () => page.locator(".zone-trace canvas").evaluate((c: HTMLCanvasElement) => c.toDataURL());
  const avant = await image();
  await page.keyboard.press("Escape");
  await expect(page.locator(".voile-pause")).toBeVisible();
  await expect(page.locator(".zone-trace canvas")).toBeHidden();
  await page.keyboard.press("o"); // sans effet pendant la pause
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Escape");
  await expect(page.locator(".voile-pause")).toBeHidden();
  await expect(presse(page, "Oui")).toHaveAttribute("aria-pressed", "false");
  expect(await image()).toBe(avant);
  await expect(page.getByLabel("Sensibilité EEG")).toHaveValue("15");
  await expect(page.locator(".bouton-page")).toHaveText("30 s");
  // Reprise à la souris aussi.
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: /^Reprendre/ }).click();
  await expect(page.locator(".voile-pause")).toBeHidden();
});

test("la frise de position : un clic va à la page visée", async ({ page }) => {
  await ouvrirDemo(page);
  const image = () => page.locator(".zone-trace canvas").evaluate((c: HTMLCanvasElement) => c.toDataURL());
  const avant = await image();
  const frise = page.locator(".frise");
  const boite = await frise.boundingBox();
  await frise.click({ position: { x: (boite?.width ?? 0) - 40, y: 12 } });
  expect(await image()).not.toBe(avant);
  await page.keyboard.press("Home");
  expect(await image()).toBe(avant);
});

test("les réglages suivent le lecteur d'un segment à l'autre", async ({ page }) => {
  await ouvrirDemo(page);
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("p");
  await page.getByRole("button", { name: /^Filtres/ }).click();
  await page.getByLabel("Passe-haut").selectOption("1");
  await page.keyboard.press("n");
  await page.keyboard.press("Enter");
  await expect(position(page)).toHaveText("Phase 1 — entraînement — segment 2/2");
  await expect(page.getByLabel("Sensibilité EEG")).toHaveValue("7");
  await expect(page.locator(".bouton-page")).toHaveText("30 s");
  // Pas de retour automatique aux valeurs par défaut : le bouton reste en couleur.
  await expect(page.locator(".bouton-filtres")).toHaveText("Filtres : 1–70 Hz · 50 Hz ▾");
  await expect(page.locator(".bouton-filtres")).toHaveClass(/modifie/);
});
