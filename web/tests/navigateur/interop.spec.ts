// Interopérabilité du chiffrement (§ 9) : un paquet produit par Python se déchiffre
// dans le navigateur ; un mauvais mot de passe est refusé proprement ; aucune
// requête ne sort de l'origine.
import { join } from "node:path";
import { expect, type Page, test } from "@playwright/test";
import { lireVerite, NOM_PAQUET } from "../outils/paquet_interop";
import type { ResultatInterop } from "./page_interop";

const dossier = () => process.env.RELEC_INTEROP_DIR as string;

async function charger(page: Page): Promise<string[]> {
  const sorties: string[] = [];
  page.on("request", (r) => {
    const url = new URL(r.url());
    if (!["http:", "data:", "blob:"].includes(url.protocol) || url.host !== "127.0.0.1:5179") {
      sorties.push(r.url());
    }
  });
  await page.goto("http://127.0.0.1:5179/tests/navigateur/page_interop.html");
  await page.locator("#paquet").setInputFiles(join(dossier(), NOM_PAQUET));
  return sorties;
}

test("un paquet produit par Python se déchiffre au bit près", async ({ page }) => {
  const verite = lireVerite(dossier());
  const sorties = await charger(page);
  const saisie = verite.mot_de_passe.toLowerCase().replaceAll("-", " ");
  const r: ResultatInterop = await page.evaluate((m) => window.interop(m), saisie);
  expect(r.erreur).toBeUndefined();
  expect(r.lecteur).toBe(verite.lecteur);
  expect(r.phase).toBe(verite.phase);
  expect(r.plan).toEqual(verite.plan);
  expect(Object.keys(r.segments ?? {}).sort()).toEqual(Object.keys(verite.segments).sort());
  for (const [sid, attendu] of Object.entries(verite.segments)) {
    const s = r.segments?.[sid];
    expect(s?.sha256).toBe(attendu.sha256);
    expect(s?.longueur).toBe(9 * attendu.n_total);
    expect(s?.meta).toMatchObject({
      store_id: sid,
      ecg_present: attendu.ecg_present,
      echelles_uV: attendu.echelles_uV,
      i_t0: attendu.i_t0,
      n_utile: attendu.n_utile,
    });
  }
  expect(sorties).toEqual([]);
});

test("un mauvais mot de passe est refusé proprement", async ({ page }) => {
  const verite = lireVerite(dossier());
  const sorties = await charger(page);
  const faux = (verite.mot_de_passe.startsWith("A") ? "B" : "A") + verite.mot_de_passe.slice(1);
  const r: ResultatInterop = await page.evaluate((m) => window.interop(m), faux);
  expect(r).toEqual({ erreur: "mot_de_passe" });
  const r2: ResultatInterop = await page.evaluate((m) => window.interop(m), "1234");
  expect(r2).toEqual({ erreur: "mot_de_passe" });
  expect(sorties).toEqual([]);
});
