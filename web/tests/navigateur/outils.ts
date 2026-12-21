// Outils communs aux tests en navigateur.
import { join } from "node:path";
import { expect, type Page } from "@playwright/test";

export const MOT_DE_PASSE_DEMO = "ESSA-RELE-CTUR-DEMX";
export const ORIGINE = "127.0.0.1:5180";

export const paquetDemo = () => join(process.env.RELEC_DEMO_DIR as string, "paquet_demo.relec");
/** Variantes du paquet démo : code CONS, et version attendue différente. */
export const paquetConsensus = () => join(process.env.RELEC_DEMO_CONS_DIR as string, "paquet_demo.relec");
export const paquetAutreVersion = () => join(process.env.RELEC_DEMO_VERSION_DIR as string, "paquet_demo.relec");
/** Paquet de contrôle du sens du temps : dents de scie sur T3 (outils/generer_paquet_demo.py). */
export const paquetDentsDeScie = () => join(process.env.RELEC_DEMO_SCIE_DIR as string, "paquet_demo.relec");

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

/** Première utilisation : profil, calibration proposée, consignes. */
export async function premiereUtilisation(page: Page, code = "DEMO"): Promise<void> {
  if (code === "CONS") {
    await page.locator("#initiales_l1").fill("AB");
    await page.locator("#initiales_l2").fill("CD");
  } else {
    await page.locator("#initiales").fill("ZZ");
    await page.locator("#specialite").fill("Neurologie");
    await page.locator("#annees_lecture_eeg").fill("12");
    await page.locator("#eeg_reanimation_par_mois").fill("40");
    await page.getByRole("radio", { name: "non" }).check();
  }
  await page.getByRole("button", { name: "Enregistrer" }).click();
  await page.getByRole("button", { name: "Valider la calibration" }).click();
  await page.locator("#consignes-lues").check();
  await page.getByRole("button", { name: "Commencer la lecture" }).click();
}

/** Ouvre un paquet démo (fichier choisi), passe la première utilisation et attend l'écran de lecture. */
export async function ouvrirDemo(
  page: Page,
  motDePasse = MOT_DE_PASSE_DEMO,
  fichier = paquetDemo(),
  code = "DEMO",
): Promise<void> {
  await page.goto("/");
  await page.locator("#fichier-paquet").setInputFiles(fichier);
  await page.locator("#mot-de-passe").fill(motDePasse);
  await page.getByRole("button", { name: "Ouvrir" }).click();
  await premiereUtilisation(page, code);
  await expect(page.locator(".zone-trace canvas")).toBeVisible();
}

/** Types des entrées du journal écrites dans IndexedDB (base relecture_*). */
export function journalStocke(page: Page): Promise<string[]> {
  return page.evaluate(async () => {
    const bases = await indexedDB.databases();
    const nom = bases
      .map((b) => b.name ?? "")
      .find((n) => n.startsWith("relecture_") && !n.startsWith("relecture_lecteur_"));
    if (!nom) return [];
    const db = await new Promise<IDBDatabase>((ok, ko) => {
      const r = indexedDB.open(nom);
      r.onsuccess = () => ok(r.result);
      r.onerror = () => ko(r.error);
    });
    const entrees = await new Promise<{ type: string }[]>((ok, ko) => {
      const r = db.transaction("journal").objectStore("journal").getAll();
      r.onsuccess = () => ok(r.result as { type: string }[]);
      r.onerror = () => ko(r.error);
    });
    db.close();
    return entrees.map((e) => e.type);
  });
}

/** Valeur `cle` du magasin meta de la base du paquet (IndexedDB), ou undefined. */
export function metaStockee(page: Page, cle: string): Promise<unknown> {
  return page.evaluate(async (cle) => {
    const bases = await indexedDB.databases();
    const nom = bases
      .map((b) => b.name ?? "")
      .find((n) => n.startsWith("relecture_") && !n.startsWith("relecture_lecteur_"));
    if (!nom) return undefined;
    const db = await new Promise<IDBDatabase>((ok, ko) => {
      const r = indexedDB.open(nom);
      r.onsuccess = () => ok(r.result);
      r.onerror = () => ko(r.error);
    });
    const v = await new Promise<unknown>((ok, ko) => {
      const r = db.transaction("meta").objectStore("meta").get(cle);
      r.onsuccess = () => ok(r.result);
      r.onerror = () => ko(r.error);
    });
    db.close();
    return v;
  }, cle);
}

/** Entrées du journal stocké (IndexedDB) : type et détails. */
export function entreesStockees(page: Page): Promise<{ type: string; details: Record<string, unknown> }[]> {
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
    const entrees = await new Promise<{ type: string; details: Record<string, unknown> }[]>((ok, ko) => {
      const r = db.transaction("journal").objectStore("journal").getAll();
      r.onsuccess = () => ok(r.result as { type: string; details: Record<string, unknown> }[]);
      r.onerror = () => ko(r.error);
    });
    db.close();
    return entrees.map((e) => ({ type: e.type, details: e.details }));
  });
}
