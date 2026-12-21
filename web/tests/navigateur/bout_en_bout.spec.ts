// Parcours complet d'un lecteur (§ 9) sur le paquet démo servi par le site : démo,
// première utilisation, entraînement, deux blocs avec leurs exports dans le geste,
// verrouillage en plein bloc puis déverrouillage avec reprise exacte, rechargement
// et reprise, import d'une sauvegarde dans un navigateur vierge ; enfin, tous les
// exports revérifiés par suivi/chaine.py (chaînes intactes, chaque export
// prolongeant le précédent, réponses égales au rejeu du journal).
import { createHash } from "node:crypto";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { type Browser, type Download, expect, type Page, test } from "@playwright/test";
import { executerPython } from "../outils/paquet_interop";
import { journalStocke, metaStockee, MOT_DE_PASSE_DEMO, premiereUtilisation, surveillerReseau } from "./outils";

const FENETRE = { width: 1366, height: 768 };
test.use({ viewport: FENETRE });

interface Entree {
  n: number;
  session: string;
  type: string;
  details: Record<string, unknown>;
}
interface ExportLu {
  lecteur: string;
  id_paquet: string;
  sha256_paquet: string;
  n_entrees: number;
  reponses: Record<string, unknown>[];
  journal: Entree[];
}
interface Fichier {
  chemin: string;
  nom: string;
  contenu: ExportLu;
}

let dossier = "";
test.beforeAll(() => {
  dossier = mkdtempSync(join(tmpdir(), "relec-e2e-"));
});
test.afterAll(() => rmSync(dossier, { recursive: true, force: true }));

let numero = 0;
async function enregistrer(d: Download): Promise<Fichier> {
  // Un sous-dossier par téléchargement : deux exports peuvent porter le même nom.
  const sous = join(dossier, String(++numero).padStart(2, "0"));
  const nom = d.suggestedFilename();
  const chemin = join(sous, nom);
  await d.saveAs(chemin);
  return { chemin, nom, contenu: JSON.parse(readFileSync(chemin, "utf-8")) as ExportLu };
}

const position = (page: Page) => page.locator(".entete .position");
const choix = (page: Page, nom: string) => page.locator(".cotation .choix", { hasText: nom }).first();

/** Touches de cotation puis Entrée ; attend le segment suivant ou l'écran de fin de bloc. */
async function coter(page: Page, touches: string[]): Promise<void> {
  const compteur = () => page.evaluate(() => document.querySelector(".entete .compteur")?.textContent ?? null);
  const avant = await compteur();
  for (const t of touches) await page.keyboard.press(t);
  await page.keyboard.press("Enter");
  await expect
    .poll(async () => (await page.locator(".fin-bloc").count()) > 0 || ![null, avant].includes(await compteur()))
    .toBe(true);
}

/** Dernière cotation d'un bloc : le téléchargement part de la touche Entrée. */
async function coterFinDeBloc(page: Page, touches: string[]): Promise<Fichier> {
  const telechargement = page.waitForEvent("download");
  for (const t of touches) await page.keyboard.press(t);
  await page.keyboard.press("Enter");
  const f = await enregistrer(await telechargement);
  await expect(page.locator(".fichier-export .nom-export")).toHaveText(f.nom);
  return f;
}

async function ouvrirParDemo(page: Page): Promise<void> {
  await page.goto("/");
  await page.getByRole("button", { name: "Essayer avec le paquet de démonstration" }).click();
  await page.locator("#mot-de-passe-demo").fill(MOT_DE_PASSE_DEMO);
  await page.getByRole("button", { name: "Ouvrir la démonstration" }).click();
}

/** Navigateur vierge : ouvre le paquet avec une sauvegarde, refait la calibration. */
async function importer(browser: Browser, paquet: string, sauvegarde: string) {
  const contexte = await browser.newContext({ viewport: FENETRE });
  const page = await contexte.newPage();
  const sorties = surveillerReseau(page);
  await page.goto("/");
  await page.locator("#fichier-paquet").setInputFiles(paquet);
  await page.locator("#mot-de-passe").fill(MOT_DE_PASSE_DEMO);
  await page.locator(".import summary").click();
  await page.locator("#fichier-sauvegarde").setInputFiles(sauvegarde);
  await page.getByRole("button", { name: "Ouvrir" }).click();
  await page.getByRole("button", { name: "Valider la calibration" }).click();
  return { contexte, page, sorties };
}

const types = (x: ExportLu) => x.journal.map((e) => e.type);
const rangDe = (e: Entree) => e.details.rang ?? (e.details.reponse as { rang?: number } | undefined)?.rang;

test("parcours complet : démo, deux blocs, verrouillage, reprise, import ; exports revérifiés par Python", async ({
  page,
  browser,
}) => {
  test.setTimeout(240_000);
  await page.clock.install();
  const sorties = surveillerReseau(page);
  const exports: Fichier[] = [];

  // 1. Démo servie par le site, mot de passe tapé ; première utilisation.
  await ouvrirParDemo(page);
  await expect(page.getByRole("heading", { name: "Votre profil" })).toBeVisible();
  await premiereUtilisation(page);
  await expect(position(page)).toHaveText("Phase 1 — entraînement — segment 1/2");

  // 2. Entraînement : deux cotations, export bloc00 dans le geste de la dernière.
  await coter(page, ["o", "a"]);
  exports.push(await coterFinDeBloc(page, ["n"]));
  await expect(page.getByRole("heading", { name: "Entraînement terminé" })).toBeVisible();
  await page.getByRole("button", { name: "Continuer" }).click();

  // 3. Bloc 1, segment 1 : ininterprétable avec artefact.
  await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 1/3");
  // Page de 20 s par défaut ; P : 30 s (même centre), page suivante (bornée à +10 s), P : 10 s (même centre).
  await page.keyboard.press("p");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("p");
  await coter(page, ["i", "t"]);

  // 4. Bloc 1, segment 2 : page suivante, sensibilité 7, oui + ralentissement, non validé…
  await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 2/3");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("o");
  await page.keyboard.press("r");
  await expect(page.getByLabel("Sensibilité EEG")).toHaveValue("7");
  // … puis 15 min d'inactivité : verrouillage, signal effacé.
  await page.clock.fastForward("14:00");
  await expect(page.locator(".zone-trace canvas")).toBeVisible();
  await page.clock.fastForward("01:10");
  await expect(page.getByRole("heading", { name: "Lecture verrouillée" })).toBeVisible();
  await expect(page.locator("canvas")).toHaveCount(0);
  await expect(page.locator(".panneau-cotation")).toHaveCount(0);
  // Mauvais mot de passe : l'écran reste verrouillé.
  await page.locator("#mot-de-passe-verrou").fill("ABCD-EFGH-JKLM-NPQR");
  await page.getByRole("button", { name: "Déverrouiller" }).click();
  await expect(page.locator(".verrou .message")).toHaveText("Mot de passe incorrect.");
  await expect(page.getByRole("heading", { name: "Lecture verrouillée" })).toBeVisible();
  // Bon mot de passe : reprise exacte (segment, cotation en cours, page, sensibilité).
  await page.locator("#mot-de-passe-verrou").fill(MOT_DE_PASSE_DEMO);
  await page.getByRole("button", { name: "Déverrouiller" }).click();
  await expect(page.locator(".zone-trace canvas")).toBeVisible();
  await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 2/3");
  await expect(choix(page, "Oui")).toHaveAttribute("aria-pressed", "true");
  await expect(choix(page, "Ralentissement")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Sensibilité EEG")).toHaveValue("7");
  await page.keyboard.press("ArrowRight"); // depuis la même page : début à +15 s
  await coter(page, []);

  // 5. Bloc 1, segment 3 : export bloc01 dans le geste, puis « Télécharger à nouveau ».
  await expect(position(page)).toHaveText("Phase 1 — bloc 1/2 — segment 3/3");
  exports.push(await coterFinDeBloc(page, ["n"]));
  await expect(page.getByRole("heading", { name: "Bloc 1/2 terminé" })).toBeVisible();
  const encore = page.waitForEvent("download");
  await page.getByRole("button", { name: "Télécharger à nouveau" }).click();
  exports.push(await enregistrer(await encore));
  await expect(page.locator(".fichier-export .nom-export")).toHaveText(exports[2]?.nom ?? "");
  await page.getByRole("button", { name: "Continuer" }).click();

  // 6. Bloc 2, segment 1, puis fermeture brutale (rechargement) une fois la validation écrite.
  await expect(position(page)).toHaveText("Phase 1 — bloc 2/2 — segment 1/3");
  await coter(page, ["n"]);
  await expect(position(page)).toHaveText("Phase 1 — bloc 2/2 — segment 2/3");
  await expect
    .poll(async () => (await journalStocke(page)).filter((t) => t === "validation").length)
    .toBe(6);
  // 20 s de lecture active du rang 7 avant la fermeture : sauvegardées hors du journal.
  await page.clock.fastForward("00:20");
  await page.mouse.move(400, 300);
  await page.clock.fastForward("00:06");
  await expect
    .poll(async () => ((await metaStockee(page, "chrono")) as { duree_ms?: number } | undefined)?.duree_ms ?? 0)
    .toBeGreaterThanOrEqual(20_000);
  await page.reload();

  // 7. Reprise : paquet rouvert, mot de passe retapé, ni profil ni calibration ni consignes.
  await ouvrirParDemo(page);
  await expect(position(page)).toHaveText("Phase 1 — bloc 2/2 — segment 2/3");
  await expect(page.locator("#initiales")).toHaveCount(0);
  await coter(page, ["o", "s"]);
  await expect(position(page)).toHaveText("Phase 1 — bloc 2/2 — segment 3/3");
  exports.push(await coterFinDeBloc(page, ["n"]));
  await expect(page.getByRole("heading", { name: "Lecture terminée" })).toBeVisible();
  expect(sorties).toEqual([]);

  // Noms des exports, effectifs cumulés, empreinte du paquet servi par le site.
  expect(exports.map((f) => f.nom.replace(/_\d{8}-\d{4}\.json$/, ""))).toEqual([
    "export_DEMO_phase1_bloc00",
    "export_DEMO_phase1_bloc01",
    "export_DEMO_phase1_bloc01",
    "export_DEMO_phase1_bloc02",
  ]);
  expect(exports.map((f) => f.contenu.reponses.length)).toEqual([2, 5, 5, 8]);
  const reponse = await page.request.get("/paquet_demo.relec");
  const octets = await reponse.body();
  const paquet = join(dossier, "paquet_demo.relec");
  writeFileSync(paquet, octets);
  const sha = createHash("sha256").update(octets).digest("hex");
  for (const f of exports) expect(f.contenu.sha256_paquet).toBe(sha);

  // Le verrouillage est consigné pendant la présentation de rang 4, sans nouvel affichage.
  const final = exports[3]?.contenu as ExportLu;
  const rang4 = final.journal.filter((e) => rangDe(e) === 4 || ["verrouillage", "deverrouillage", "deverrouillage_refuse"].includes(e.type));
  expect(rang4.map((e) => e.type)).toEqual([
    "affichage",
    "navigation",
    "sensibilite",
    "verrouillage",
    "deverrouillage_refuse",
    "deverrouillage",
    "navigation",
    "validation",
  ]);
  expect(rang4.filter((e) => e.type === "navigation").map((e) => e.details.debut_ms)).toEqual([5000, 15000]);
  const r4 = final.reponses.find((r) => r.rang === 4) as Record<string, unknown>;
  expect(r4).toMatchObject({ reponse: "oui", type_ralentissement: true, sensibilite_finale: 7, n_pages_vues: 3 });
  expect(r4.duree_active_ms as number).toBeLessThan(5 * 60_000);
  expect(final.reponses.find((r) => r.rang === 3)).toMatchObject({ reponse: "ininterpretable", artefact: true });
  expect(final.reponses.map((r) => r.rang)).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
  // Début de page des affichages et des changements de longueur (depuis 1.0.0-rc3).
  const details = (rang: number, type: string) =>
    final.journal.filter((e) => e.type === type && rangDe(e) === rang).map((e) => e.details);
  expect(details(3, "affichage")).toEqual([expect.objectContaining({ debut_ms: -10000, page_s: 20 })]);
  expect(details(3, "longueur_page")).toEqual([
    expect.objectContaining({ rang: 3, page_s: 30, debut_ms: -15000 }),
    expect.objectContaining({ rang: 3, page_s: 10, debut_ms: 20000 }),
  ]);
  // Largeur du tracé (px) et base de temps (millièmes de mm/s) : la base de temps est
  // inversement proportionnelle à la longueur de page, à largeur égale.
  const [l30, l10] = details(3, "longueur_page") as { largeur_trace_px: number; mm_par_s_milliemes: number }[];
  const a3 = details(3, "affichage")[0] as { largeur_trace_px: number; mm_par_s_milliemes: number };
  expect(a3.largeur_trace_px).toBeGreaterThan(500);
  expect(l30?.largeur_trace_px).toBe(a3.largeur_trace_px);
  expect((l10?.mm_par_s_milliemes ?? 0) / a3.mm_par_s_milliemes).toBeCloseTo(2, 2);
  expect((a3.mm_par_s_milliemes / (l30?.mm_par_s_milliemes ?? 1))).toBeCloseTo(1.5, 2);
  const r3 = final.reponses.find((r) => r.rang === 3) as Record<string, unknown>;
  expect(r3.mm_par_s_final_milliemes).toBe(l10?.mm_par_s_milliemes);
  expect(details(3, "navigation").map((d) => d.debut_ms)).toEqual([10000]);
  expect(details(4, "affichage")).toEqual([expect.objectContaining({ debut_ms: -5000, page_s: 10 })]);
  // Rang 7, affiché dans deux sessions : temps actif cumulé, deux sessions.
  const affichages7 = final.journal.filter((e) => e.type === "affichage" && rangDe(e) === 7);
  expect(new Set(affichages7.map((e) => e.session)).size).toBe(2);
  const r7 = final.reponses.find((r) => r.rang === 7) as Record<string, unknown>;
  expect(r7.n_sessions).toBe(2);
  expect(r7.duree_active_ms as number).toBeGreaterThanOrEqual(20_000);
  expect(final.reponses.filter((r) => r.rang !== 7).map((r) => r.n_sessions)).toEqual(Array(7).fill(1));
  const ouvertures = final.journal.filter((e) => e.type === "ouverture");
  expect(ouvertures).toHaveLength(2);
  expect(ouvertures[0]?.session).not.toBe(ouvertures[1]?.session);
  expect(types(final).filter((t) => t === "fin_bloc")).toHaveLength(3);

  // Portion de la fenêtre affichée : la même, lue dans les nouveaux champs ou déduite
  // des règles de navigation (anciens journaux).
  const finalChemin = exports[3]?.chemin as string;
  const vu = executerPython("suivi/portion.py", finalChemin);
  const regles = executerPython("suivi/portion.py", finalChemin, "--regles", "--page-defaut", "20");
  expect(vu.stderr + regles.stderr).toBe("");
  expect(vu.stdout).toContain("rang 3 : 15 s avant, 40 s après");
  expect(vu.stdout).toContain("rang 4 : 5 s avant, 25 s après");
  expect(regles.stdout).toBe(vu.stdout);

  // 8. Import d'une sauvegarde dans des navigateurs vierges.
  // a) Export de fin de bloc 1 : la lecture reprend au premier segment du bloc 2.
  const a = await importer(browser, paquet, exports[1]?.chemin as string);
  await expect(position(a.page)).toHaveText("Phase 1 — bloc 2/2 — segment 1/3");
  await coter(a.page, ["n"]);
  const t = a.page.waitForEvent("download");
  await a.page.getByRole("button", { name: "Exporter" }).click();
  const divergent = await enregistrer(await t);
  expect(a.sorties).toEqual([]);
  await a.contexte.close();
  // b) Export final : la lecture est terminée, les deux blocs sont comptés.
  const b = await importer(browser, paquet, exports[3]?.chemin as string);
  await expect(b.page.locator(".fin-bloc h1")).toHaveText("À bientôt");
  await expect(b.page.locator(".progression-lecture")).toContainText("Blocs terminés2 / 2");
  await expect(b.page.locator(".progression-lecture")).toContainText("Présentations restantes0");
  expect(b.sorties).toEqual([]);
  await b.contexte.close();

  // 9. Vérification par Python de tous les exports du lecteur.
  const python = executerPython("suivi/chaine.py", ...exports.map((f) => f.chemin));
  expect(python.stderr).toBe("");
  expect(python.status, python.stdout).toBe(0);
  const lignes = python.stdout.trim().split("\n");
  expect(lignes.filter((l) => l.endsWith(": intègre"))).toHaveLength(4);
  expect(lignes.at(-1)).toBe(`suite DEMO, paquet ${final.id_paquet} : 4 exports, chacun prolonge le précédent`);
  // Chaque export commence bien par tout le précédent (même contrôle, côté navigateur).
  for (let i = 1; i < exports.length; i++) {
    const avant = exports[i - 1]?.contenu.journal ?? [];
    expect(exports[i]?.contenu.journal.slice(0, avant.length)).toEqual(avant);
  }
  // L'export du navigateur où l'on a importé puis continué est intègre, mais ne prolonge
  // pas la lecture d'origine : la suite est refusée.
  const melange = executerPython("suivi/chaine.py", ...[...exports, divergent].map((f) => f.chemin));
  expect(melange.status).toBe(1);
  expect(melange.stdout).toContain(`${divergent.nom} : intègre`);
  expect(melange.stdout).toContain("ne prolonge pas");
});
