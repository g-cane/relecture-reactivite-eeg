// Chaîne complète sur données synthétiques (§ 7 et § 9) : préparation, paquets, exports
// simulés de L1 et de L2 avec des discordances, discordances.py
// (outils/generer_chaine_complete.py) ; puis, ici, séance de consensus complète dans le
// navigateur avec ses exports, vérification par chaine.py, lever_aveugle.py en deux
// lancements (verrou, commit, fusion) et contrôle de cohérence : chaque segment
// discordant a sa réponse CONS dans consensus_phase1.csv.
import { spawnSync } from "node:child_process";
import { mkdirSync, readdirSync, readFileSync, rmSync } from "node:fs";
import { join } from "node:path";
import { expect, type Page, test } from "@playwright/test";
import { executerPython, lancerPython } from "../outils/paquet_interop";
import { premiereUtilisation, surveillerReseau } from "./outils";

test.use({ viewport: { width: 1366, height: 768 } });

interface VeriteChaine {
  phase: number;
  racine: string;
  config: string;
  engagements: string;
  exports: string;
  secret: string;
  cons: { chemin: string; mot_de_passe: string; n: number };
  discordants: string[];
  segments_plan_cons: string[];
}

let dossier = "";
let v: VeriteChaine;
test.beforeAll(() => {
  test.setTimeout(180_000);
  dossier = lancerPython("generer_chaine_complete.py", "relec-chaine-");
  v = JSON.parse(readFileSync(join(dossier, "verite_chaine.json"), "utf-8")) as VeriteChaine;
});
test.afterAll(() => {
  if (dossier) rmSync(dossier, { recursive: true, force: true });
});

/** Fichiers d'export, tous lecteurs confondus (sous-dossiers compris). */
function fichiersExport(racine: string): string[] {
  return readdirSync(racine, { recursive: true, encoding: "utf-8" })
    .filter((f) => /(^|[/\\])export_[^/\\]*\.json$/.test(f))
    .map((f) => join(racine, f))
    .sort();
}

/** Séance de consensus complète : « ininterprétable » partout ; exports enregistrés. */
async function seanceConsensus(page: Page, n: number, sortie: string): Promise<string[]> {
  await page.goto("/");
  await page.locator("#fichier-paquet").setInputFiles(v.cons.chemin);
  await page.locator("#mot-de-passe").fill(v.cons.mot_de_passe);
  await page.getByRole("button", { name: "Ouvrir" }).click();
  await expect(page.getByRole("heading", { name: "Consensus" })).toBeVisible();
  await premiereUtilisation(page, "CONS");
  mkdirSync(sortie, { recursive: true });
  const noms: string[] = [];
  for (let rang = 1; rang <= n; rang++) {
    await expect(page.locator(".zone-trace canvas")).toBeVisible();
    await expect(page.locator(".entete .compteur")).toHaveText(new RegExp(`^${rang}\\s*/\\s*${n}$`));
    if (rang === 2) {
      // Export à la demande en cours de séance : la suite des exports CONS est vérifiée.
      const demande = page.waitForEvent("download");
      await page.locator(".exporter").click();
      const d = await demande;
      expect(d.suggestedFilename()).toMatch(/^export_CONS_phase1_bloc01_\d{8}-\d{4}\.json$/);
      // Même nom que l'export de fin de bloc s'il tombe dans la même minute : renommé.
      await d.saveAs(join(sortie, "export_CONS_a_la_demande.json"));
      noms.push(d.suggestedFilename());
    }
    const telechargement = page.waitForEvent("download", { timeout: 5_000 }).catch(() => null);
    await page.keyboard.press("i");
    await page.keyboard.press("Enter");
    await expect
      .poll(
        async () =>
          (await page.locator(".fin-bloc").count()) > 0 ||
          (await page.evaluate(() => document.querySelector(".entete .compteur")?.textContent ?? null)) !==
            `${rang} / ${n}`,
      )
      .toBe(true);
    if ((await page.locator(".fin-bloc").count()) > 0) {
      const d = await telechargement;
      expect(d, "export de fin de bloc").not.toBeNull();
      if (d) {
        await d.saveAs(join(sortie, d.suggestedFilename()));
        noms.push(d.suggestedFilename());
      }
      if (rang < n) await page.getByRole("button", { name: "Continuer" }).click();
    }
  }
  await expect(page.getByRole("heading", { name: "Lecture terminée" })).toBeVisible();
  return noms;
}

function commit(fichier: string): void {
  const g = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-C", v.racine];
  for (const args of [["init", "-q"], ["add", fichier], ["commit", "-q", "-m", "verrou"]]) {
    const r = spawnSync("git", [...g, ...args], { encoding: "utf-8" });
    expect(r.status, r.stderr).toBe(0);
  }
}

test("chaîne complète : consensus dans le navigateur, chaine.py, levée d'aveugle en deux temps", async ({ page }) => {
  test.setTimeout(240_000);
  expect(v.cons.n).toBeGreaterThan(0);
  expect(v.segments_plan_cons).toEqual(v.discordants);
  const sorties = surveillerReseau(page);

  // 1. Séance de consensus complète, avec ses exports.
  const noms = await seanceConsensus(page, v.cons.n, join(v.exports, "CONS"));
  expect(noms.length).toBeGreaterThan(1);
  expect(noms.every((x) => /^export_CONS_phase1_bloc\d\d_\d{8}-\d{4}\.json$/.test(x))).toBe(true);
  expect(sorties).toEqual([]);

  // 2. chaine.py : tous les exports intègres, chaque suite cohérente.
  const fichiers = fichiersExport(v.exports);
  const c = executerPython("suivi/chaine.py", ...fichiers);
  expect(c.status, c.stdout + c.stderr).toBe(0);
  expect(c.stdout).not.toMatch(/erreur/);
  for (const lecteur of ["L1", "L2", "CONS"]) {
    expect(c.stdout).toMatch(new RegExp(`suite ${lecteur}, paquet \\w+ : \\d+ exports, chacun prolonge le précédent`));
  }

  // 3. lever_aveugle.py : verrou, refus tant qu'il n'est pas committé, puis fusion.
  const lever = () =>
    executerPython(
      "suivi/lever_aveugle.py", "--phase", "1", v.exports,
      "--config", v.config, "--dossier-engagements", v.engagements,
    );
  const l1 = lever();
  expect(l1.status, l1.stderr).toBe(0);
  expect(l1.stdout).toContain("Verrou écrit : engagements/verrou_phase1.json");
  const l2 = lever();
  expect(l2.status).toBe(2);
  expect(l2.stderr).toContain("pas committé");
  commit(join("engagements", "verrou_phase1.json"));
  const l3 = lever();
  expect(l3.status, l3.stderr).toBe(0);
  expect(l3.stdout).toContain(`consensus : ${v.cons.n}`);

  // 4. Cohérence : chaque segment discordant a sa réponse CONS, qui fait la réponse finale.
  const lu = executerPython(
    "-c",
    "import json,sys,pandas as pd;" +
      "print(json.dumps(pd.read_csv(sys.argv[1],dtype=str,keep_default_na=False).to_dict('records')))",
    join(v.secret, "consensus_phase1.csv"),
  );
  expect(lu.status, lu.stderr).toBe(0);
  const lignes = JSON.parse(lu.stdout) as Record<string, string>[];
  const parSegment = new Map(lignes.map((l) => [l.segment_id as string, l]));
  for (const seg of v.discordants) {
    const l = parSegment.get(seg);
    expect(l, `segment discordant ${seg} absent`).toBeDefined();
    expect(l).toMatchObject({ l1: "oui", l2: "non", consensus: "ininterpretable", finale: "ininterpretable", origine: "consensus" });
  }
  const autres = lignes.filter((l) => !v.discordants.includes(l.segment_id as string));
  expect(autres.length).toBeGreaterThan(0);
  expect(autres.every((l) => l.origine === "accord" && l.consensus === "" && l.finale === "oui")).toBe(true);
});
