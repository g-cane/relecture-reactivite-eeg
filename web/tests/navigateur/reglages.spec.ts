// Réglages de lecture (§ 6.3) : longueur de page 10, 20 ou 30 s (20 s par défaut) et
// recentrage ; bouton des filtres et touche F ; bandeau de largeur et base de temps,
// journalisées.
import { expect, type Page, test } from "@playwright/test";
import { entreesStockees, ouvrirDemo } from "./outils";

test.use({ viewport: { width: 1920, height: 1080 } });

interface Mesure {
  largeur_trace_px: number;
  mm_par_s_milliemes: number;
}

const details = async (page: Page, type: string) =>
  (await entreesStockees(page)).filter((e) => e.type === type).map((e) => e.details);

test("longueur de page : 20 s par défaut, cycle 30, 10, 20 s ; le centre est gardé, puis borné", async ({ page }) => {
  await ouvrirDemo(page);
  const bouton = page.locator(".bouton-page");
  await expect(bouton).toHaveText("20 s");
  await expect.poll(async () => (await details(page, "affichage"))[0]).toMatchObject({ page_s: 20, debut_ms: -10000 });
  // Début −10 s (page centrée). → : +10 s. Puis P trois fois, → (borné à +20 s), P trois fois.
  const touches = ["ArrowRight", "p", "p", "p", "ArrowRight", "p", "p", "p"];
  const attendus = ["20 s", "30 s", "10 s", "20 s", "20 s", "30 s", "10 s", "20 s"];
  for (const [i, t] of touches.entries()) {
    await page.keyboard.press(t);
    await expect(bouton).toHaveText(attendus[i] as string);
  }
  await expect
    .poll(async () => (await details(page, "longueur_page")).map((d) => [d.page_s, d.debut_ms]))
    .toEqual([
      [30, 5000], // centre +20 s : début +5 s
      [10, 15000], // centre +20 s
      [20, 10000], // centre +20 s
      [30, 10000], // centre +30 s : début +15 s, borné à +10 s (la page finit à +40 s)
      [10, 20000], // centre +25 s
      [20, 15000], // centre +25 s
    ]);
  expect((await details(page, "navigation")).map((d) => d.debut_ms)).toEqual([10000, 20000]);
});

// La touche F a la même place en AZERTY et en QWERTY (KeyF) ; elle est lue par caractère.
for (const [nom, code] of [
  ["AZERTY", "KeyF"],
  ["QWERTY", "KeyF"],
] as const) {
  test(`touche F (${nom}) : ouvre et ferme le menu des filtres, sans toucher à la cotation`, async ({ page }) => {
    await ouvrirDemo(page);
    const menu = page.locator(".menu-filtres");
    const bouton = page.locator(".bouton-filtres");
    const presser = (key: string) =>
      page.evaluate(
        ([k, c]) =>
          (document.activeElement ?? document.body).dispatchEvent(
            new KeyboardEvent("keydown", { key: k, code: c, bubbles: true, cancelable: true }),
          ),
        [key, code] as const,
      );
    await expect(menu).toBeHidden();
    await presser("f");
    await expect(menu).toBeVisible();
    await expect(bouton).toHaveAttribute("aria-expanded", "true");
    await presser("F");
    await expect(menu).toBeHidden();
    await expect(bouton).toHaveAttribute("aria-expanded", "false");
    // Aucune action de cotation : aucun choix enfoncé, rien de journalisé.
    await expect(page.locator(".cotation [aria-pressed='true']")).toHaveCount(0);
    const types = (await entreesStockees(page)).map((e) => e.type);
    expect(types.filter((t) => ["validation", "filtres", "pause"].includes(t))).toEqual([]);
    // Menu ouvert par F, filtre changé, puis la cotation au clavier marche toujours.
    await presser("f");
    await page.getByLabel("Passe-bas").selectOption("30");
    await expect(bouton).toHaveText("Filtres : 0,5–30 Hz · 50 Hz ▾");
    await expect(bouton).toHaveClass(/modifie/);
    await presser("f");
    await expect(menu).toBeHidden();
    await page.keyboard.press("o");
    await expect(page.locator(".cotation .choix", { hasText: "Oui" }).first()).toHaveAttribute("aria-pressed", "true");
    // Ctrl+F reste au navigateur.
    await page.evaluate(() =>
      document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "f", code: "KeyF", ctrlKey: true, bubbles: true })),
    );
    await expect(menu).toBeHidden();
  });
}

test.describe("fenêtre de 1272 px, puis de 1920 px", () => {
  test.use({ viewport: { width: 1272, height: 900 } });
  test("bandeau avec la base de temps ; largeur du tracé et base de temps journalisées", async ({ page }) => {
    await ouvrirDemo(page);
    const bandeau = page.locator(".bandeau-largeur");
    await expect(bandeau).toBeVisible();
    await expect(bandeau).toHaveAttribute("role", "status");
    const texteBase = (await page.locator(".base-temps").textContent()) ?? "";
    const mm = /(\d+,\d) mm\/s/.exec(texteBase)?.[1];
    await expect(bandeau).toHaveText(
      `Fenêtre étroite : agrandissez-la ou passez en plein écran (F11). Base de temps actuelle : ${mm} mm/s.`,
    );
    // Non bloquant : on navigue et on change la page.
    await page.keyboard.press("p");
    const mm30 = /(\d+,\d) mm\/s/.exec((await page.locator(".base-temps").textContent()) ?? "")?.[1];
    await expect(bandeau).toContainText(`Base de temps actuelle : ${mm30} mm/s.`);

    const aff = (await details(page, "affichage"))[0] as unknown as Mesure;
    const lp = (await details(page, "longueur_page"))[0] as unknown as Mesure;
    expect(aff.largeur_trace_px).toBeGreaterThan(500);
    expect(aff.largeur_trace_px).toBeLessThan(1272);
    expect((aff.mm_par_s_milliemes / 1000).toFixed(1).replace(".", ",")).toBe(mm);
    expect((lp.mm_par_s_milliemes / 1000).toFixed(1).replace(".", ",")).toBe(mm30);
    expect(lp.largeur_trace_px).toBe(aff.largeur_trace_px);

    // 1920 px : le seuil est franchi, le bandeau disparaît ; c'est journalisé.
    await page.setViewportSize({ width: 1920, height: 900 });
    await expect(bandeau).toBeHidden();
    await expect.poll(async () => (await details(page, "fenetre_etroite")).length).toBe(2);
    const [avant, apres] = (await details(page, "fenetre_etroite")) as Record<string, unknown>[];
    expect(avant).toEqual({ largeur_px: 1272, etroite: true, largeur_trace_px: null, mm_par_s_milliemes: null });
    expect(apres).toMatchObject({ largeur_px: 1920, etroite: false });
    expect(apres?.largeur_trace_px as number).toBeGreaterThan(aff.largeur_trace_px);
    expect(apres?.mm_par_s_milliemes as number).toBeGreaterThan(lp.mm_par_s_milliemes);

    // La réponse porte la base de temps à la validation.
    await page.keyboard.press("n");
    await page.keyboard.press("Enter");
    await expect(page.locator(".entete .position")).toHaveText("Phase 1 — entraînement — segment 2/2");
    const validation = (await details(page, "validation"))[0]?.reponse as {
      mm_par_s_final_milliemes: number;
      longueur_page_finale: number;
    };
    const texteFinal = /(\d+,\d) mm\/s/.exec((await page.locator(".base-temps").textContent()) ?? "")?.[1];
    expect((validation.mm_par_s_final_milliemes / 1000).toFixed(1).replace(".", ",")).toBe(texteFinal);
    expect(validation.longueur_page_finale).toBe(30);
  });
});
