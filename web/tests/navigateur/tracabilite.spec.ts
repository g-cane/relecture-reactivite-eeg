// Traçabilité (§ 6.5 et § 6.7) : IndexedDB, journal chaîné, export revérifié par
// Python, SHA-256 du paquet égal à hashlib, reprise après rechargement, import d'une
// sauvegarde dans un navigateur vierge, refus d'un second onglet.
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { type Download, expect, type Page, test } from "@playwright/test";
import { executerPython } from "../outils/paquet_interop";
import { MOT_DE_PASSE_DEMO, ouvrirDemo, paquetDemo, surveillerReseau } from "./outils";

test.use({ viewport: { width: 1366, height: 768 } });

interface EntreeExport {
  n: number;
  session: string;
  type: string;
  details: Record<string, unknown>;
}
interface ExportLu {
  format: string;
  lecteur: string;
  sha256_paquet: string;
  commit_app: string;
  exporte_le: string;
  n_entrees: number;
  calibration: unknown;
  reponses: Record<string, unknown>[];
  journal: EntreeExport[];
}

const position = (page: Page) => page.locator(".entete .position");
const dossiers: string[] = [];
test.afterAll(() => {
  for (const d of dossiers) rmSync(d, { recursive: true, force: true });
});

async function enregistrer(d: Download): Promise<{ chemin: string; contenu: ExportLu }> {
  const dossier = mkdtempSync(join(tmpdir(), "relec-dl-"));
  dossiers.push(dossier);
  const chemin = join(dossier, d.suggestedFilename());
  await d.saveAs(chemin);
  return { chemin, contenu: JSON.parse(readFileSync(chemin, "utf-8")) as ExportLu };
}

/** Cote « non », valide (au clavier) et attend la présentation suivante ou la fin du bloc. */
async function coterNon(page: Page): Promise<void> {
  const lire = () => page.evaluate(() => document.querySelector(".entete .compteur")?.textContent ?? null);
  const avant = await lire();
  await page.keyboard.press("n");
  await page.keyboard.press("Enter");
  // Le segment suivant est affiché (autre compteur), ou l'écran de fin de bloc.
  await expect
    .poll(async () => (await page.locator(".fin-bloc").count()) > 0 || ![null, avant].includes(await lire()))
    .toBe(true);
}

/** Types des entrées du journal écrites dans IndexedDB (base relecture_*). */
function journalStocke(page: Page): Promise<string[]> {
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

const shaHashlib = () => readFileSync(`${paquetDemo()}.sha256`, "utf-8").split(/\s+/)[0];

test("export de fin de bloc, revérifié par Python ; SHA-256 égal à hashlib", async ({ page }) => {
  const sorties = surveillerReseau(page);
  await ouvrirDemo(page);
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowUp");
  await coterNon(page);
  const telechargement = page.waitForEvent("download");
  await page.keyboard.press("o");
  await page.keyboard.press("x");
  await page.locator(".cotation input[type=text]").fill("ondes « lentes » ✓ 🧠");
  await page.locator(".cotation input[type=text]").press("Enter");
  const d = await telechargement;
  expect(d.suggestedFilename()).toMatch(/^export_DEMO_phase1_bloc00_\d{8}-\d{4}\.json$/);
  await expect(page.getByRole("heading", { name: "Entraînement terminé" })).toBeVisible();
  await expect(page.locator(".progression-lecture")).toContainText("Présentations restantes6");

  const { chemin, contenu } = await enregistrer(d);
  const python = executerPython("suivi/chaine.py", chemin);
  expect(python.stdout).toContain("intègre");
  expect(python.status).toBe(0);

  expect(contenu.sha256_paquet).toBe(shaHashlib());
  expect(contenu.n_entrees).toBe(contenu.journal.length);
  expect(contenu.commit_app).toMatch(/^([0-9a-f]{40}|inconnu)$/);
  expect(Number.isNaN(Date.parse(contenu.exporte_le))).toBe(false);
  expect(contenu.calibration).not.toBeNull();
  expect(contenu.reponses).toHaveLength(2);
  for (const r of contenu.reponses) {
    expect(r.entrainement).toBe(true);
    expect(r.sha256_paquet).toBe(shaHashlib());
    for (const k of ["t_affichage_ms", "t_validation_ms", "duree_active_ms", "sensibilite_finale"]) {
      expect(Number.isSafeInteger(r[k]), k).toBe(true);
    }
  }
  expect(contenu.reponses[0]?.sensibilite_finale).toBe(7);
  expect(contenu.reponses[1]?.autre_texte).toBe("ondes « lentes » ✓ 🧠");
  const types = contenu.journal.map((e) => e.type);
  expect(types[0]).toBe("ouverture");
  for (const t of ["empreinte_paquet", "calibration", "affichage", "navigation", "sensibilite", "validation", "fin_bloc", "export"]) {
    expect(types, t).toContain(t);
  }
  expect(types.at(-1)).toBe("export");
  const ouverture = contenu.journal[0]?.details ?? {};
  expect(Object.keys(ouverture).sort()).toEqual(["commit_app", "id_paquet", "lecteur", "navigateur", "version_app"]);
  const empreinte = contenu.journal.find((e) => e.type === "empreinte_paquet");
  expect(empreinte?.details.sha256_paquet).toBe(shaHashlib());
  expect(sorties).toEqual([]);
});

test("reprise après rechargement, puis import dans un navigateur vierge", async ({ page, browser }) => {
  await ouvrirDemo(page);
  await coterNon(page);
  await coterNon(page);
  await page.getByRole("button", { name: "Continuer" }).click();
  await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 1/3");
  await coterNon(page);
  await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 2/3");
  // Ctrl+Z, puis rechargement : on reprend sur la présentation rouverte, avec sa cotation.
  await page.keyboard.press("Control+z");
  await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 1/3");
  // On recharge une fois la réouverture écrite dans IndexedDB.
  await expect.poll(async () => (await journalStocke(page)).includes("reouverture")).toBe(true);
  await page.reload();
  await page.locator("#fichier-paquet").setInputFiles(paquetDemo());
  await page.locator("#mot-de-passe").fill(MOT_DE_PASSE_DEMO);
  await page.getByRole("button", { name: "Ouvrir" }).click();
  // La calibration est conservée : pas de nouvel écran de calibration.
  await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 1/3");
  await expect(page.locator(".cotation .choix", { hasText: "Non" }).first()).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Enter");
  await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 2/3");

  const telechargement = page.waitForEvent("download");
  await page.getByRole("button", { name: "Exporter" }).click();
  const { chemin, contenu } = await enregistrer(await telechargement);
  expect(executerPython("suivi/chaine.py", chemin).status).toBe(0);
  const ouvertures = contenu.journal.filter((e) => e.type === "ouverture");
  expect(ouvertures).toHaveLength(2);
  expect(ouvertures[0]?.session).not.toBe(ouvertures[1]?.session);
  expect(contenu.reponses.map((r) => r.rang)).toEqual([1, 2, 3]);
  expect(contenu.reponses[2]?.rouverte).toBe(true);
  expect(contenu.journal.map((e) => e.type)).toContain("reouverture");

  // Navigateur vierge : on importe l'export et on reprend au même endroit.
  const contexte = await browser.newContext({ viewport: { width: 1366, height: 768 } });
  const autre = await contexte.newPage();
  await autre.goto("/");
  await autre.locator("#fichier-paquet").setInputFiles(paquetDemo());
  await autre.locator("#mot-de-passe").fill(MOT_DE_PASSE_DEMO);
  await autre.locator(".import summary").click();
  await autre.locator("#fichier-sauvegarde").setInputFiles(chemin);
  await autre.getByRole("button", { name: "Ouvrir" }).click();
  // Le profil et les consignes suivent la sauvegarde ; la calibration dépend de l'écran.
  await autre.getByRole("button", { name: "Valider la calibration" }).click();
  await expect(autre.locator(".entete .position")).toHaveText("Phase 1 — bloc 1/2 — segment 2/3");

  // Le premier navigateur a continué : sa chaîne n'est plus un préfixe de celle de l'autre.
  await coterNon(page);
  const t2 = page.waitForEvent("download");
  await page.getByRole("button", { name: "Exporter" }).click();
  const deuxieme = await enregistrer(await t2);
  await coterNon(autre);
  await autre.reload();
  await autre.locator("#fichier-paquet").setInputFiles(paquetDemo());
  await autre.locator("#mot-de-passe").fill(MOT_DE_PASSE_DEMO);
  await autre.locator(".import summary").click();
  await autre.locator("#fichier-sauvegarde").setInputFiles(deuxieme.chemin);
  await autre.getByRole("button", { name: "Ouvrir" }).click();
  await expect(autre.locator(".ouverture .message")).toContainText("lecture plus récente ou différente");
  await contexte.close();
});

test("refuse une sauvegarde altérée et un second onglet", async ({ page, context }) => {
  await ouvrirDemo(page);
  await coterNon(page);
  const telechargement = page.waitForEvent("download");
  await page.getByRole("button", { name: "Exporter" }).click();
  const { chemin, contenu } = await enregistrer(await telechargement);

  const second = await context.newPage();
  await second.goto("/");
  await second.locator("#fichier-paquet").setInputFiles(paquetDemo());
  await second.locator("#mot-de-passe").fill(MOT_DE_PASSE_DEMO);
  await second.getByRole("button", { name: "Ouvrir" }).click();
  await expect(second.locator(".ouverture .message")).toContainText("déjà ouvert dans un autre onglet");
  await page.close();

  (contenu.reponses[0] as Record<string, unknown>).reponse = "oui";
  const altere = join(chemin, "..", "altere.json");
  writeFileSync(altere, JSON.stringify(contenu), "utf-8");
  await second.locator(".import summary").click();
  await second.locator("#fichier-sauvegarde").setInputFiles(altere);
  await second.locator("#mot-de-passe").fill(MOT_DE_PASSE_DEMO);
  await second.getByRole("button", { name: "Ouvrir" }).click();
  await expect(second.locator(".ouverture .message")).toContainText("Sauvegarde refusée : elle est altérée");
});
