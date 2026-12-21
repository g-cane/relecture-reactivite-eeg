// Fin de bloc (export dans le geste du lecteur), fenêtre étroite consignée,
// verrouillage après inactivité, consensus, démo, écart de version (§ 6.1 à 6.8).
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { type Download, expect, type Page, test } from "@playwright/test";
import {
  MOT_DE_PASSE_DEMO,
  ouvrirDemo,
  paquetAutreVersion,
  paquetConsensus,
  premiereUtilisation,
  surveillerReseau,
} from "./outils";

test.use({ viewport: { width: 1366, height: 768 } });

interface ExportLu {
  lecteur: string;
  profil: Record<string, unknown>;
  reponses: Record<string, unknown>[];
  journal: { type: string; details: Record<string, unknown> }[];
}

const dossiers: string[] = [];
test.afterAll(() => {
  for (const d of dossiers) rmSync(d, { recursive: true, force: true });
});

async function lire(d: Download): Promise<ExportLu> {
  const dossier = mkdtempSync(join(tmpdir(), "relec-dl4-"));
  dossiers.push(dossier);
  const chemin = join(dossier, d.suggestedFilename());
  await d.saveAs(chemin);
  return JSON.parse(readFileSync(chemin, "utf-8")) as ExportLu;
}

/** Cote « non », valide au clavier et attend le segment suivant ou la fin du bloc. */
async function coterNon(page: Page): Promise<void> {
  const compteur = () => page.evaluate(() => document.querySelector(".entete .compteur")?.textContent ?? null);
  const avant = await compteur();
  await page.keyboard.press("n");
  await page.keyboard.press("Enter");
  await expect
    .poll(async () => (await page.locator(".fin-bloc").count()) > 0 || ![null, avant].includes(await compteur()))
    .toBe(true);
}

async function exporter(page: Page): Promise<ExportLu> {
  const t = page.waitForEvent("download");
  await page.getByRole("button", { name: "Exporter" }).click();
  return lire(await t);
}

test("fin de bloc : le téléchargement part dans le geste de la validation, nom exact affiché", async ({ page }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { activations: { nom: string; actif: boolean | null }[] };
    w.activations = [];
    const clic = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function (this: HTMLAnchorElement) {
      if (this.download) {
        const ua = (navigator as Navigator & { userActivation?: { isActive: boolean } }).userActivation;
        w.activations.push({ nom: this.download, actif: ua ? ua.isActive : null });
      }
      return clic.call(this);
    };
  });
  await ouvrirDemo(page);
  await coterNon(page);
  const telechargement = page.waitForEvent("download");
  await page.keyboard.press("n");
  await page.keyboard.press("Enter");
  const d = await telechargement;
  await expect(page.getByRole("heading", { name: "Entraînement terminé" })).toBeVisible();
  await expect(page.locator(".nom-export")).toHaveText(d.suggestedFilename());
  await expect(page.locator(".fichier-export")).toContainText("dossier Téléchargements");
  const activations = await page.evaluate(
    () => (window as unknown as { activations: { nom: string; actif: boolean | null }[] }).activations,
  );
  expect(activations).toHaveLength(1);
  expect(activations[0]?.nom).toBe(d.suggestedFilename());
  expect(activations[0]?.actif).not.toBe(false); // null : API absente de ce navigateur
  const contenu = await lire(d);
  expect(contenu.journal.at(-1)?.type).toBe("export");
  expect(contenu.journal.at(-2)?.type).toBe("fin_bloc");

  // « Télécharger à nouveau » : un nouvel export, dont le nom s'affiche.
  const t2 = page.waitForEvent("download");
  await page.getByRole("button", { name: "Télécharger à nouveau" }).click();
  const d2 = await t2;
  await expect(page.locator(".nom-export")).toHaveText(d2.suggestedFilename());
  expect((await lire(d2)).journal.filter((e) => e.type === "export")).toHaveLength(2);
});

test.describe("zone de tracé étroite", () => {
  test.use({ viewport: { width: 1200, height: 800 } });
  test("l'avertissement non bloquant est consigné dans le journal, en entiers", async ({ page }) => {
    await ouvrirDemo(page);
    await expect(page.locator(".bandeau-largeur")).toContainText("Zone de tracé étroite");
    await page.setViewportSize({ width: 1920, height: 800 });
    await expect(page.locator(".bandeau-largeur")).toBeHidden();
    const x = await exporter(page);
    const largeur = x.journal.filter((e) => e.type === "bandeau_largeur").map((e) => e.details);
    const entier = expect.any(Number);
    expect(largeur).toEqual([
      {
        evenement: "affiche",
        largeur_fenetre_px: 1200,
        page_s: 20,
        largeur_trace_px: entier,
        largeur_trace_dixiemes_mm: entier,
        mm_par_s_milliemes: entier,
      },
      {
        evenement: "masque",
        largeur_fenetre_px: 1920,
        page_s: 20,
        largeur_trace_px: entier,
        largeur_trace_dixiemes_mm: entier,
        mm_par_s_milliemes: entier,
      },
    ]);
    for (const d of largeur) for (const v of Object.values(d)) if (typeof v === "number") expect(Number.isSafeInteger(v)).toBe(true);
    expect((largeur[0]?.largeur_trace_dixiemes_mm as number) < 3000).toBe(true);
    expect((largeur[1]?.largeur_trace_dixiemes_mm as number) >= 3000).toBe(true);
  });
});

test("verrouillage après 15 min : signal effacé, mauvais mot de passe sans perte, reprise à l'identique", async ({
  page,
}) => {
  await page.clock.install();
  await ouvrirDemo(page);
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("o");
  await page.keyboard.press("a");
  await page.clock.fastForward("14:00");
  await expect(page.locator(".zone-trace canvas")).toBeVisible();
  await page.clock.fastForward("01:10");
  await expect(page.getByRole("heading", { name: "Lecture verrouillée" })).toBeVisible();
  await expect(page.locator("canvas")).toHaveCount(0);
  await expect(page.locator(".panneau-cotation")).toHaveCount(0);

  await page.locator("#mot-de-passe-verrou").fill("ABCD-EFGH-JKLM-NPQR");
  await page.getByRole("button", { name: "Déverrouiller" }).click();
  await expect(page.locator(".verrou .message")).toHaveText("Mot de passe incorrect.");
  await expect(page.getByRole("heading", { name: "Lecture verrouillée" })).toBeVisible();

  await page.locator("#mot-de-passe-verrou").fill(MOT_DE_PASSE_DEMO.toLowerCase());
  await page.getByRole("button", { name: "Déverrouiller" }).click();
  await expect(page.locator(".zone-trace canvas")).toBeVisible();
  await expect(page.locator(".entete .position")).toHaveText("Phase 1 — entraînement — segment 1/2");
  await expect(page.locator(".cotation .choix", { hasText: "Oui" }).first()).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".cotation .choix", { hasText: "Accélération" }).first()).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.keyboard.press("ArrowRight");
  const x = await exporter(page);
  const types = x.journal.map((e) => e.type);
  expect(types).toEqual(expect.arrayContaining(["verrouillage", "deverrouillage_refuse", "deverrouillage"]));
  // Même page qu'avant le verrouillage (pages de 20 s) : la page suivante démarre à +20 s.
  const nav = x.journal.filter((e) => e.type === "navigation").map((e) => e.details.debut_ms);
  expect(nav).toEqual([10000, 20000]);
  const sens = x.journal.filter((e) => e.type === "sensibilite").map((e) => e.details.uV_par_mm);
  expect(sens).toEqual([7]);
});

test("consensus : profil aux initiales des deux relecteurs, export sans réponses individuelles", async ({ page }) => {
  await page.goto("/");
  await page.locator("#fichier-paquet").setInputFiles(paquetConsensus());
  await page.locator("#mot-de-passe").fill(MOT_DE_PASSE_DEMO);
  await page.getByRole("button", { name: "Ouvrir" }).click();
  await expect(page.getByRole("heading", { name: "Consensus" })).toBeVisible();
  await expect(page.locator("#specialite")).toHaveCount(0);
  await premiereUtilisation(page, "CONS");
  await expect(page.locator(".zone-trace canvas")).toBeVisible();
  await coterNon(page);
  const t = page.waitForEvent("download");
  await page.keyboard.press("n");
  await page.keyboard.press("Enter");
  const d = await t;
  expect(d.suggestedFilename()).toMatch(/^export_CONS_phase1_bloc00_/);
  const x = await lire(d);
  expect(x.lecteur).toBe("CONS");
  expect(x.profil).toEqual({ type: "consensus", code: "CONS", initiales_l1: "AB", initiales_l2: "CD" });
  expect(x.reponses.every((r) => r.lecteur === "CONS")).toBe(true);
  // Rien des relecteurs individuels : ni code L1 ou L2, ni champ qui leur serait propre,
  // hors des initiales du profil.
  const cles: string[] = [];
  const valeurs: unknown[] = [];
  const parcourir = (v: unknown): void => {
    if (Array.isArray(v)) v.forEach(parcourir);
    else if (v && typeof v === "object") {
      for (const [k, w] of Object.entries(v)) {
        cles.push(k);
        parcourir(w);
      }
    } else valeurs.push(v);
  };
  parcourir(x);
  expect(cles.filter((k) => /l[12]$/i.test(k)).sort()).toEqual(
    ["initiales_l1", "initiales_l1", "initiales_l2", "initiales_l2"],
  );
  expect(valeurs.filter((v) => v === "L1" || v === "L2")).toEqual([]);
  await expect(page.locator("body")).not.toContainText(/L1|L2/);
});

test("démo : paquet servi par le site, mot de passe affiché puis tapé", async ({ page }) => {
  const sorties = surveillerReseau(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Essayer avec le paquet de démonstration" }).click();
  await expect(page.locator(".mot-de-passe-affiche")).toHaveText(MOT_DE_PASSE_DEMO);
  await page.locator("#mot-de-passe-demo").fill("ABCD-EFGH-JKLM-NPQR");
  await page.getByRole("button", { name: "Ouvrir la démonstration" }).click();
  await expect(page.locator(".demo .message")).toHaveText("Mot de passe incorrect.");
  await page.locator("#mot-de-passe-demo").fill(MOT_DE_PASSE_DEMO);
  await page.getByRole("button", { name: "Ouvrir la démonstration" }).click();
  await expect(page.getByRole("heading", { name: "Votre profil" })).toBeVisible();
  await premiereUtilisation(page, "DEMO");
  await expect(page.locator(".zone-trace canvas")).toBeVisible();
  await expect(page.locator(".liste-consignes")).toHaveCount(0);
  expect(sorties).toEqual([]);
});

test("écart de version : avertissement affiché et consigné", async ({ page }) => {
  await ouvrirDemo(page, MOT_DE_PASSE_DEMO, paquetAutreVersion());
  await expect(page.locator(".bandeau-avertissement", { hasText: "9.9.9" })).toBeVisible();
  const x = await exporter(page);
  const v = x.journal.find((e) => e.type === "version_differente");
  expect(v?.details.version_app_attendue).toBe("9.9.9");
  expect(x.journal.map((e) => e.type)).toEqual(expect.arrayContaining(["profil", "calibration", "consignes"]));
});
