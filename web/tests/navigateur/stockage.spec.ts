// Stockage persistant (§ 6.7) : quand navigator.storage.persist() est refusé, bandeau
// non bloquant ; nouvelle demande à chaque fin de bloc ; l'état n'est journalisé qu'à
// la première réponse de la session, puis seulement quand il change.
import { expect, type Page, test } from "@playwright/test";
import { ouvrirDemo } from "./outils";

test.use({ viewport: { width: 1366, height: 768 } });

const BANDEAU =
  "Votre navigateur peut effacer vos réponses : exportez à chaque fin de bloc. Chrome ou Edge recommandés.";

/** États journalisés (entrées « stockage » du journal stocké). */
function etatsJournalises(page: Page): Promise<boolean[]> {
  return page.evaluate(async () => {
    const nom = (await indexedDB.databases())
      .map((b) => b.name ?? "")
      .find((n) => n.startsWith("relecture_") && !n.startsWith("relecture_lecteur_"));
    if (!nom) return [];
    const db = await new Promise<IDBDatabase>((ok, ko) => {
      const r = indexedDB.open(nom);
      r.onsuccess = () => ok(r.result);
      r.onerror = () => ko(r.error);
    });
    const entrees = await new Promise<{ type: string; details: { persistant?: boolean } }[]>((ok, ko) => {
      const r = db.transaction("journal").objectStore("journal").getAll();
      r.onsuccess = () => ok(r.result as { type: string; details: { persistant?: boolean } }[]);
      r.onerror = () => ko(r.error);
    });
    db.close();
    return entrees.filter((e) => e.type === "stockage").map((e) => e.details.persistant === true);
  });
}

/**
 * Remplace navigator.storage.persist() (sur le prototype, pour tous les navigateurs) :
 * réponses successives données, la dernière répétée ; nombre d'appels dans
 * `window.demandesPersistance`.
 */
function simulerPersist(reponses: boolean[]): void {
  let n = 0;
  const cible = (globalThis as { StorageManager?: { prototype: object } }).StorageManager?.prototype ?? navigator.storage;
  Object.defineProperty(cible, "persist", {
    configurable: true,
    writable: true,
    value: () => Promise.resolve(reponses[Math.min(n++, reponses.length - 1)] as boolean),
  });
  Object.defineProperty(window, "demandesPersistance", { configurable: true, get: () => n });
}

/** Cote « non » les `n` segments restants du bloc, jusqu'à l'écran de fin de bloc `titre`. */
async function coterJusquAuBloc(page: Page, n: number, titre: string): Promise<void> {
  const compteur = () => page.evaluate(() => document.querySelector(".entete .compteur")?.textContent ?? null);
  for (let i = 0; i < n; i++) {
    await expect(page.locator(".zone-trace canvas")).toBeVisible();
    const avant = await compteur();
    expect(avant).not.toBeNull();
    await page.keyboard.press("n");
    await page.keyboard.press("Enter");
    await expect
      .poll(async () => (await page.locator(".fin-bloc").count()) > 0 || ![null, avant].includes(await compteur()))
      .toBe(true);
  }
  await expect(page.getByRole("heading", { name: titre })).toBeVisible();
}

test("persist() refusé, puis accordé : bandeau, nouvelle demande à chaque fin de bloc", async ({ page }) => {
  await page.addInitScript(simulerPersist, [false, false, true]);
  await ouvrirDemo(page);
  const bandeau = page.locator(".bandeau-stockage");
  await expect(bandeau).toHaveText(BANDEAU);
  await expect(bandeau).toHaveAttribute("role", "status");
  await expect.poll(() => etatsJournalises(page)).toEqual([false]);

  // Non bloquant : la lecture continue. Fin de l'entraînement : nouvelle demande, encore
  // refusée ; rien de plus au journal, le bandeau reste (aussi sur l'écran de fin de bloc).
  await coterJusquAuBloc(page, 2, "Entraînement terminé");
  await expect.poll(() => page.evaluate(() => (window as unknown as { demandesPersistance: number }).demandesPersistance)).toBe(2);
  await expect(bandeau).toBeVisible();
  expect(await etatsJournalises(page)).toEqual([false]);

  // Fin du bloc 1 : accordée ; changement journalisé, bandeau retiré.
  await page.getByRole("button", { name: "Continuer" }).click();
  await coterJusquAuBloc(page, 3, "Bloc 1/2 terminé");
  await expect.poll(() => etatsJournalises(page)).toEqual([false, true]);
  await expect(bandeau).toHaveCount(0);
});

test("persist() accordé d'emblée : ni bandeau, ni nouvelle entrée en fin de bloc", async ({ page }) => {
  await page.addInitScript(simulerPersist, [true]);
  await ouvrirDemo(page);
  await expect.poll(() => etatsJournalises(page)).toEqual([true]);
  await coterJusquAuBloc(page, 2, "Entraînement terminé");
  await expect(page.locator(".bandeau-stockage")).toHaveCount(0);
  expect(await etatsJournalises(page)).toEqual([true]);
});
