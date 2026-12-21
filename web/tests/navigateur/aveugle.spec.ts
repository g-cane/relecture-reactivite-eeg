// Aveugle (§ 1, § 6.3 et § 9), côté application. Paquets construits par le vrai chemin
// de préparation (outils/generer_paquet_aveugle.py) : vrais segments de plusieurs
// types, fantômes, doublons, ancres. On lit chaque paquet en entier, puis on vérifie
// que rien ne permet de distinguer les segments :
// - DOM (textes, attributs, classes, data-*, titres) : identique d'une présentation à
//   l'autre, aux nombres près, à présence de l'ECG et entraînement égaux ;
// - dessin (marqueur, frise, axe) et bornes de navigation : strictement identiques pour
//   toutes les présentations, que la durée de stimulation de la clé soit nulle ou
//   positive (abscisses et styles ; les ordonnées suivent la mise en page, qui dépend
//   du signal) ;
// - IndexedDB, localStorage, sessionStorage, journal, exports, console : aucune clé ni
//   valeur de la clé secrète, et la même structure d'entrées quelle que soit la catégorie.
// Le volet paquets (taille des blocs, identifiants et leur ordre) est dans tests/test_aveugle.py.
import { readFileSync, rmSync } from "node:fs";
import { join } from "node:path";
import { type Download, expect, type Page, test } from "@playwright/test";
import { lancerPython } from "../outils/paquet_interop";
import { premiereUtilisation, surveillerReseau } from "./outils";

test.use({ viewport: { width: 1366, height: 768 } });

interface Segment {
  categorie: string;
  doublon: boolean;
  ancre: boolean;
  duree_stim_s: number;
  ecg_present: boolean;
  segment_id: string;
  presentation_id: string;
}
interface PaquetTest {
  nom: string;
  chemin: string;
  mot_de_passe: string;
  lecteur: string;
  phase: number;
  plan: string[];
}
interface Verite {
  paquets: PaquetTest[];
  segments: Record<string, Segment>;
  interdits: { cles: string[]; valeurs: string[] };
}

/** Libellés des catégories secrètes (l'entraînement est signalé aux relecteurs, § 6.2). */
const CATEGORIES = ["appel", "clap", "pince", "fantome", "fantôme", "doublon", "ancre"];

let dossier = "";
let verite: Verite;
test.beforeAll(() => {
  test.setTimeout(180_000);
  dossier = lancerPython("generer_paquet_aveugle.py", "relec-aveugle-");
  verite = JSON.parse(readFileSync(join(dossier, "verite_aveugle.json"), "utf-8")) as Verite;
});
test.afterAll(() => {
  if (dossier) rmSync(dossier, { recursive: true, force: true });
});

// Enregistre les appels de dessin des canvas (sauf les points des traces, trop nombreux
// et propres au signal), avec le style courant et le canvas qui les reçoit.
function instrumenter(): void {
  const w = window as unknown as { __dessins: unknown[]; __canvas: WeakMap<HTMLCanvasElement, number> };
  w.__dessins = [];
  w.__canvas = new WeakMap();
  let n = 0;
  const P = CanvasRenderingContext2D.prototype as unknown as Record<string, (...a: unknown[]) => unknown>;
  const methodes = ["fillRect", "strokeRect", "clearRect", "rect", "moveTo", "lineTo", "arc", "fillText", "strokeText", "setLineDash", "translate", "rotate", "drawImage"];
  for (const m of methodes) {
    const f = P[m];
    if (typeof f !== "function") continue;
    P[m] = function (this: CanvasRenderingContext2D, ...a: unknown[]) {
      const trace = (m === "moveTo" || m === "lineTo") && this.strokeStyle === "#000000";
      if (!trace) {
        if (!w.__canvas.has(this.canvas)) w.__canvas.set(this.canvas, ++n);
        w.__dessins.push({
          canvas: w.__canvas.get(this.canvas),
          classe: this.canvas.className,
          m,
          a: a.map((x) => (typeof x === "number" ? Math.round(x * 100) / 100 : Array.isArray(x) ? x.join(",") : typeof x === "string" ? x : "objet")),
          remplissage: String(this.fillStyle),
          trait: String(this.strokeStyle),
          pointilles: this.getLineDash().join(","),
          epaisseur: this.lineWidth,
        });
      }
      return f.apply(this, a);
    };
  }
}

/** Arguments qui ne dépendent pas de la mise en page verticale (donc du signal). */
const ABSCISSES: Record<string, number[]> = {
  fillRect: [0, 2],
  strokeRect: [0, 2],
  clearRect: [0, 2],
  rect: [0, 2],
  moveTo: [0],
  lineTo: [0],
  arc: [0, 2, 3, 4],
  fillText: [0, 1],
  strokeText: [0, 1],
  translate: [0],
};

interface Appel {
  canvas: number;
  classe: string;
  m: string;
  a: unknown[];
  remplissage: string;
  trait: string;
  pointilles: string;
  epaisseur: number;
}

/** Dessins des canvas présents à l'écran, sans les ordonnées ; puis remise à zéro. */
async function dessinsCourants(page: Page): Promise<string[]> {
  const appels = await page.evaluate(() => {
    const w = window as unknown as { __dessins: Appel[]; __canvas: WeakMap<HTMLCanvasElement, number> };
    const vivants = new Set([...document.querySelectorAll("canvas")].map((c) => w.__canvas.get(c)));
    const a = w.__dessins.filter((d) => vivants.has(d.canvas));
    w.__dessins = [];
    return a;
  });
  const lignes = appels.map((d) => {
    const garder = ABSCISSES[d.m];
    const a = garder ? garder.map((i) => d.a[i]) : d.a;
    return JSON.stringify([d.classe, d.m, a, d.remplissage, d.trait, d.pointilles, d.epaisseur]);
  });
  return [...new Set(lignes)].sort();
}

/** DOM complet (balises, attributs triés, textes), nombres remplacés par « # ». */
function domNormalise(page: Page): Promise<string> {
  return page.evaluate(() => {
    const serialiser = (n: Node): string => {
      if (n.nodeType === Node.TEXT_NODE) return (n.textContent ?? "").replace(/\s+/g, " ").trim();
      if (!(n instanceof Element)) return "";
      const attributs = [...n.attributes].map((a) => `${a.name}=${a.value}`).sort().join(" ");
      const etats =
        n instanceof HTMLInputElement || n instanceof HTMLSelectElement || n instanceof HTMLTextAreaElement
          ? ` valeur=${n.value}`
          : "";
      return `<${n.tagName.toLowerCase()} ${attributs}${etats}>${[...n.childNodes].map(serialiser).join("")}</>`;
    };
    return `${document.title}|${serialiser(document.documentElement)}`.replace(/\d+/g, "#");
  });
}

/** Tout ce que l'application a stocké : IndexedDB (clés et valeurs), localStorage, sessionStorage. */
function stockage(page: Page): Promise<unknown> {
  return page.evaluate(async () => {
    const lire = (nom: string) =>
      new Promise<Record<string, unknown>>((ok, ko) => {
        const r = indexedDB.open(nom);
        r.onerror = () => ko(r.error);
        r.onsuccess = async () => {
          const db = r.result;
          const sortie: Record<string, unknown> = {};
          for (const magasin of [...db.objectStoreNames]) {
            sortie[magasin] = await new Promise((ok2, ko2) => {
              const t = db.transaction(magasin).objectStore(magasin);
              const cles = t.getAllKeys();
              const valeurs = t.getAll();
              valeurs.onsuccess = () => ok2({ cles: cles.result, valeurs: valeurs.result });
              valeurs.onerror = () => ko2(valeurs.error);
            });
          }
          db.close();
          ok(sortie);
        };
      });
    const bases: Record<string, unknown> = {};
    for (const b of await indexedDB.databases()) if (b.name) bases[b.name] = await lire(b.name);
    const local = Object.fromEntries(Object.keys(localStorage).map((k) => [k, localStorage.getItem(k)]));
    const session = Object.fromEntries(Object.keys(sessionStorage).map((k) => [k, sessionStorage.getItem(k)]));
    return { indexeddb: bases, localStorage: local, sessionStorage: session };
  });
}

/** Clés et valeurs de la clé secrète trouvées dans un objet, ou dans un texte. */
function interdits(objet: unknown, ou: string): string[] {
  const cles = new Set(verite.interdits.cles.map((c) => c.toLowerCase()));
  const valeurs = verite.interdits.valeurs.filter((v) => v.length >= 4);
  const mots = new RegExp(`(^|[^\\p{L}])(${CATEGORIES.join("|")})s?($|[^\\p{L}])`, "iu");
  const trouves: string[] = [];
  const texte = (t: string, chemin: string) => {
    if (mots.test(t) || valeurs.some((v) => t.includes(v))) trouves.push(`${chemin} : valeur secrète`);
  };
  const parcourir = (v: unknown, chemin: string): void => {
    if (typeof v === "string") texte(v, chemin);
    else if (Array.isArray(v)) v.forEach((x, i) => parcourir(x, `${chemin}[${i}]`));
    else if (v && typeof v === "object") {
      for (const [k, x] of Object.entries(v)) {
        if (cles.has(k.toLowerCase())) trouves.push(`${chemin}.${k} : clé secrète`);
        texte(k, `${chemin}.${k}`);
        parcourir(x, `${chemin}.${k}`);
      }
    }
  };
  parcourir(objet, ou);
  return trouves;
}

/** Structure d'un objet : ses clés, récursivement (sans les valeurs). */
function structure(v: unknown): string {
  if (Array.isArray(v)) return `[${[...new Set(v.map(structure))].sort().join(",")}]`;
  if (v && typeof v === "object") {
    return `{${Object.keys(v).sort().map((k) => `${k}:${structure((v as Record<string, unknown>)[k])}`).join(",")}}`;
  }
  return typeof v;
}

/** Premier écart entre deux textes, avec un peu de contexte (pour les messages d'échec). */
function ecart(a: string, b: string): string {
  let i = 0;
  while (i < a.length && a[i] === b[i]) i++;
  return `…${a.slice(Math.max(0, i - 120), i + 120)}…\n  ≠\n…${b.slice(Math.max(0, i - 120), i + 120)}…`;
}

const groupes = <T>(paires: [string, T][]) => {
  const m = new Map<string, T[]>();
  for (const [k, v] of paires) m.set(k, [...(m.get(k) ?? []), v]);
  return m;
};

interface Vue {
  rang: number;
  sid: string;
  /** DOM à l'ouverture, puis à chaque borne et au retour à l'origine. */
  dom: string;
  dessins: string;
  /** Dessins de toute la navigation jusqu'aux deux bornes, puis retour à l'origine. */
  navigation: string;
  textes: string;
  /** « Rouvrir la précédente » possible : dépend de la seule position dans le bloc. */
  rouvrir: boolean;
}

function deuxImages(page: Page): Promise<unknown> {
  return page.evaluate(() => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok))));
}

/** Lit tout le paquet (« non » partout) en relevant, à chaque présentation, DOM et dessins. */
async function lireTout(page: Page, p: PaquetTest, exports: Download[]): Promise<Vue[]> {
  await page.goto("/");
  await page.locator("#fichier-paquet").setInputFiles(p.chemin);
  await page.locator("#mot-de-passe").fill(p.mot_de_passe);
  await page.getByRole("button", { name: "Ouvrir" }).click();
  await premiereUtilisation(page, p.lecteur);
  const vues: Vue[] = [];
  for (let rang = 1; rang <= p.plan.length; rang++) {
    await expect(page.locator(".zone-trace canvas")).toBeVisible();
    await expect(page.locator(".entete .compteur")).toHaveText(new RegExp(`^${rang}\\s*/\\s*${p.plan.length}$`));
    // Deux images : le dessin initial est fait.
    await deuxImages(page);
    const dom = await domNormalise(page);
    const dessins = (await dessinsCourants(page)).join("\n");
    // Navigation jusqu'aux deux bornes (au-delà : sans effet), puis « Origine ».
    const navigation: string[] = [];
    const domNavigation: string[] = [];
    for (const [touche, n] of [["ArrowLeft", 6], ["ArrowRight", 10], ["Home", 1]] as const) {
      for (let i = 0; i < n; i++) await page.keyboard.press(touche);
      await deuxImages(page);
      domNavigation.push(touche, await domNormalise(page));
      navigation.push(touche, ...(await dessinsCourants(page)));
    }
    vues.push({
      rang,
      sid: p.plan[rang - 1] as string,
      dom: [dom, ...domNavigation].join("\n"),
      dessins,
      navigation: navigation.join("\n"),
      textes: await page.evaluate(() => `${document.title}\n${document.body.innerText}`),
      rouvrir: await page.locator(".rouvrir").isEnabled(),
    });
    const telechargement = page.waitForEvent("download", { timeout: 5_000 }).catch(() => null);
    await page.keyboard.press("n");
    await page.keyboard.press("Enter");
    await expect
      .poll(
        async () =>
          (await page.locator(".fin-bloc").count()) > 0 ||
          (await page.evaluate(() => document.querySelector(".entete .compteur")?.textContent ?? null)) !==
            `${rang} / ${p.plan.length}`,
      )
      .toBe(true);
    if ((await page.locator(".fin-bloc").count()) > 0) {
      const d = await telechargement;
      if (d) exports.push(d);
      vues.at(-1)!.textes += `\n${await page.evaluate(() => document.body.innerText)}`;
      if (rang < p.plan.length) await page.getByRole("button", { name: "Continuer" }).click();
    }
  }
  await expect(page.getByRole("heading", { name: "Lecture terminée" })).toBeVisible();
  return vues;
}

for (const phase of [1, 2]) {
  test(`aveugle, phase ${phase} : rien ne distingue vrais segments, fantômes, types et doublons`, async ({ page }) => {
    test.setTimeout(240_000);
    const p = verite.paquets.find((x) => x.phase === phase && x.lecteur === "L1") as PaquetTest;
    const seg = (sid: string) => verite.segments[sid] as Segment;
    await page.addInitScript(instrumenter);
    // Stockage non persistant, réponse immédiate : le bandeau est là dès l'ouverture, pour
    // toutes les présentations (la réponse du navigateur arrive à un instant variable).
    await page.addInitScript(() => {
      const cible = (globalThis as { StorageManager?: { prototype: object } }).StorageManager?.prototype ?? navigator.storage;
      Object.defineProperty(cible, "persist", { configurable: true, writable: true, value: () => Promise.resolve(false) });
    });
    const consoles: { type: string; texte: string }[] = [];
    page.on("console", (m) => consoles.push({ type: m.type(), texte: m.text() }));
    page.on("pageerror", (e) => consoles.push({ type: "pageerror", texte: String(e) }));
    const sorties = surveillerReseau(page);
    const telechargements: Download[] = [];

    const vues = await lireTout(page, p, telechargements);
    const categories = new Set(vues.map((v) => seg(v.sid).categorie));
    // Le jeu doit contenir ce qu'il faut distinguer, sinon le test ne prouverait rien.
    expect(categories.has("fantome")).toBe(true);
    expect(vues.some((v) => seg(v.sid).doublon)).toBe(true);
    if (phase === 2) expect([...categories]).toEqual(expect.arrayContaining(["clap", "pince"]));

    // Durée de stimulation de la clé : nulle ou positive (l'application ne la reçoit pas).
    const classeDuree = (v: Vue) => (seg(v.sid).duree_stim_s > 0 ? "positive" : "nulle");

    // 1. DOM, à l'ouverture puis pendant la navigation jusqu'aux bornes : à contexte
    // public égal (ECG, entraînement, réouverture possible), identique pour toutes les
    // présentations, quelles que soient la catégorie et la durée.
    const parContexte = groupes(
      vues.map(
        (v) => [`${seg(v.sid).ecg_present}|${seg(v.sid).categorie === "entrainement"}|${v.rouvrir}`, v] as [string, Vue],
      ),
    );
    let domDurees = 0;
    for (const [contexte, liste] of parContexte) {
      const [premier, ...autres] = [...new Set(liste.map((v) => v.dom))];
      expect(autres.length, `DOM variable (${contexte}) : ${autres.map((x) => ecart(premier as string, x)).join("\n\n")}`).toBe(0);
      if (new Set(liste.map(classeDuree)).size === 2) domDurees++;
    }
    expect(domDurees).toBeGreaterThan(0);

    // 2. Dessin et bornes de navigation : à ECG égal, strictement identiques pour toutes
    // les présentations. Le contrôle doit porter : un même groupe réunit des durées
    // nulles et positives, et des catégories différentes ; un autre, les deux
    // présentations d'un doublon.
    const parEcg = groupes(vues.map((v) => [`${seg(v.sid).ecg_present}`, v] as [string, Vue]));
    let mixtes = 0;
    let durees = 0;
    let doublons = 0;
    for (const [cle, liste] of parEcg) {
      const [premier, ...autres] = [...new Set(liste.map((v) => v.dessins))];
      expect(autres.length, `dessin variable (ECG ${cle}) : ${autres.map((x) => ecart(premier as string, x)).join("\n\n")}`).toBe(0);
      const [nav, ...navAutres] = [...new Set(liste.map((v) => v.navigation))];
      expect(navAutres.length, `navigation variable (ECG ${cle}) : ${navAutres.map((x) => ecart(nav as string, x)).join("\n\n")}`).toBe(0);
      if (new Set(liste.map((v) => seg(v.sid).categorie)).size > 1) mixtes++;
      if (new Set(liste.map(classeDuree)).size === 2) durees++;
      const ids = liste.map((v) => seg(v.sid).segment_id);
      if (new Set(ids).size < ids.length) doublons++;
    }
    expect(mixtes).toBeGreaterThan(0);
    expect(durees).toBeGreaterThan(0);
    expect(doublons).toBeGreaterThan(0);
    // Les bornes atteintes sont [−40 s ; +40 s] : graduations extrêmes de la navigation.
    const graduations = new Set(
      vues.flatMap((v) => v.navigation.split("\n").filter((l) => l.startsWith("[")).map((l) => JSON.parse(l) as unknown[]).filter((l) => l[1] === "fillText").map((l) => String((l[2] as unknown[])[0]))),
    );
    expect([...graduations]).toEqual(expect.arrayContaining(["−40 s", "40 s", "0 s"]));
    expect([...graduations].filter((g) => /^−?(4[1-9]|[5-9]\d|\d{3,}) s$/.test(g))).toEqual([]);
    // Aucun repère de fin : un seul texte « Stim » dans le tracé et un seul dans la frise
    // (son repère à t = 0), aucun pointillé.
    for (const v of vues) {
      const stims = v.dessins
        .split("\n")
        .filter((l) => l.includes('"fillText",["Stim"'))
        .map((l) => String((JSON.parse(l) as unknown[])[0]));
      expect(stims.sort()).toEqual(["", "frise"]);
      expect(`${v.dessins}\n${v.navigation}`).not.toMatch(/"setLineDash",\["\d/);
    }
    // Et le dessin du marqueur ne contient que « Stim » comme texte propre au segment.
    const textesDessines = new Set(
      vues.flatMap((v) => v.dessins.split("\n").map((l) => JSON.parse(l) as unknown[]).filter((l) => l[1] === "fillText").map((l) => String((l[2] as unknown[])[0]))),
    );
    expect(interdits([...textesDessines], "canvas")).toEqual([]);

    // 3. Textes visibles, stockage, exports, console : rien de la clé secrète.
    expect(interdits(vues.map((v) => v.textes), "textes")).toEqual([]);
    const stocke = await stockage(page);
    expect(interdits(stocke, "stockage")).toEqual([]);
    const exports = await Promise.all(
      telechargements.map(async (d) => ({ nom: d.suggestedFilename(), contenu: JSON.parse(readFileSync(await d.path(), "utf-8")) as Record<string, unknown> })),
    );
    expect(exports.length).toBeGreaterThan(0);
    expect(interdits(exports, "exports")).toEqual([]);
    expect(consoles.filter((c) => ["log", "info", "debug", "trace"].includes(c.type))).toEqual([]);
    expect(interdits(consoles, "console")).toEqual([]);
    expect(sorties).toEqual([]);

    // 4. Journal et réponses : même structure pour toutes les catégories.
    const final = exports.at(-1)?.contenu as { journal: { type: string; details: Record<string, unknown> }[]; reponses: Record<string, unknown>[] };
    const sidDuRang = (rang: unknown) => (typeof rang === "number" ? p.plan[rang - 1] : undefined);
    const parType = new Map<string, Map<string, Set<string>>>();
    for (const e of final.journal) {
      const rang = e.details.rang ?? (e.details.reponse as { rang?: number } | undefined)?.rang;
      const sid = sidDuRang(rang);
      if (!sid) continue;
      const parCat = parType.get(e.type) ?? new Map<string, Set<string>>();
      const cat = seg(sid).categorie === "entrainement" ? "entrainement" : seg(sid).doublon ? "doublon" : seg(sid).categorie;
      parCat.set(cat, (parCat.get(cat) ?? new Set()).add(structure(e.details)));
      parType.set(e.type, parCat);
    }
    expect(parType.get("validation")?.size).toBeGreaterThan(1);
    // Positions visitées pendant la navigation : la même suite pour chaque présentation.
    const positions = new Map<number, number[]>();
    for (const e of final.journal) {
      if (e.type !== "navigation") continue;
      const rang = e.details.rang as number;
      positions.set(rang, [...(positions.get(rang) ?? []), e.details.debut_ms as number]);
    }
    const suites = new Set([...positions.values()].map((s) => s.join(",")));
    expect(positions.size).toBe(p.plan.length);
    expect(suites.size).toBe(1);
    const suite = [...positions.values()][0] as number[];
    expect([Math.min(...suite), Math.max(...suite)]).toEqual([-40_000, 20_000]);
    for (const [type, parCat] of parType) {
      const formes = new Set([...parCat.values()].map((s) => [...s].sort().join("|")));
      expect(formes.size, `structure de « ${type} » variable selon la catégorie`).toBe(1);
    }
    expect(new Set(final.reponses.map(structure)).size).toBe(1);
    expect(final.reponses).toHaveLength(p.plan.length);
  });
}
