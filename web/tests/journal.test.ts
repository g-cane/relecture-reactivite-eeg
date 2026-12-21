// Journal persistant, reconstruction de l'état, export et import (§ 6.5 et § 6.7),
// SHA-256 du paquet en flux comparé à hashlib.
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, describe, expect, inject, it } from "vitest";
import { hacherSource } from "../src/empreinte/flux";
import { canonique } from "../src/journal/canonique";
import { type Entree, verifierChaine } from "../src/journal/chaine";
import { construireExport, estPrefixe, type Export, nomExport, verifierExport } from "../src/journal/export";
import { Journal } from "../src/journal/journal";
import { rejouer } from "../src/journal/rejeu";
import type { Index } from "../src/relec/paquet";
import { type ReponseEnregistree, Session } from "../src/session/session";
import { StockageMemoire } from "../src/stockage/stockage";
import { executerPython, lireVerite, NOM_PAQUET } from "./outils/paquet_interop";

const SHA = "a".repeat(64);

function index(): Index {
  const blocs = [0, 0, 1, 1, 1, 2, 2];
  return {
    version_format: "2",
    id_paquet: "p0",
    lecteur: "L1",
    phase: 1,
    version_app_attendue: "0",
    plan: blocs.map((b, i) => ({
      rang: i + 1,
      bloc: b,
      presentation_id: `p${i}`,
      store_id: `s${i}`,
      entrainement: b === 0,
    })),
    blocs: {},
    config_lecture: {},
    geometrie: { n_voies: 9, n_total: 10, taille_meta: 4096 },
  };
}

function reponse(rang: number, bloc: number, autre = ""): ReponseEnregistree {
  return {
    lecteur: "L1",
    phase: 1,
    bloc,
    rang,
    presentation_id: `p${rang - 1}`,
    store_id: `s${rang - 1}`,
    entrainement: bloc === 0,
    reponse: autre ? "oui" : "non",
    type_acceleration: false,
    type_ralentissement: false,
    type_sirpids: false,
    type_autre: Boolean(autre),
    autre_texte: autre,
    artefact: false,
    t_affichage_ms: 1_765_000_000_000 + rang * 60_000,
    t_validation_ms: 1_765_000_030_000 + rang * 60_000,
    duree_active_ms: 20_000 + rang,
    n_sessions: 1,
    n_pages_vues: 3,
    longueur_page_finale: 10,
    mm_par_s_final_milliemes: 30000,
    sensibilite_finale: 7,
    filtres_finaux: { passe_haut_mHz: 500, passe_bas_mHz: 70_000, coupe_bande: true },
    rouverte: false,
    version_app: "0.1.0",
    sha256_paquet: SHA,
  };
}

let t = 0;
const horloges = { maintenant: () => 1_765_000_000_000 + ++t, mono: () => t + 0.4 };

/** Une lecture simulée : trois validations, une réouverture puis la recotation, une fin de bloc. */
async function lecture(stockage = new StockageMemoire()) {
  const j = new Journal(stockage, [], "0011223344556677", horloges);
  const s = new Session(index());
  void j.consigner("ouverture", { lecteur: "L1", id_paquet: "p0", version_app: "0.1.0", commit_app: "x" });
  void j.consigner("empreinte_paquet", { sha256_paquet: SHA, taille_octets: 1234 });
  for (const [rang, bloc] of [[1, 0], [2, 0], [3, 1]] as const) {
    void j.consigner("affichage", { rang, bloc, presentation_id: `p${rang - 1}` });
    const r = reponse(rang, bloc, rang === 3 ? "pointes « lentes »" : "");
    s.enregistrer(r);
    void j.consigner("validation", { reponse: r }, { reponse: r });
  }
  const r3 = s.rouvrir() as ReponseEnregistree;
  void j.consigner("reouverture", { rang: r3.rang }, { supprimer: r3.rang });
  const r3b = { ...r3, reponse: "ininterpretable" as const, type_autre: false, autre_texte: "", rouverte: true };
  s.enregistrer(r3b);
  await j.consigner("validation", { reponse: r3b }, { reponse: r3b });
  return { j, s, stockage };
}

function exporter(j: Journal, s: Session): Export {
  return construireExport({
    version_app: "0.1.0",
    commit_app: "x",
    exporte_le: "2026-12-16T10:00:00.000Z",
    id_paquet: "p0",
    lecteur: "L1",
    phase: 1,
    sha256_paquet: SHA,
    profil: null,
    calibration: { largeurCartePx: 323.5, pxParMm: 3.779, devicePixelRatio: 1, date: "x" },
    reponses: s.reponses,
    journal: [...j.entrees],
  });
}

const dossiers: string[] = [];
afterAll(() => {
  for (const d of dossiers) rmSync(d, { recursive: true, force: true });
});

describe("journal persistant", () => {
  it("écrit les entrées dans l'ordre, chacune avec son effet sur les réponses", async () => {
    const { j, s, stockage } = await lecture();
    await j.vider();
    const local = await stockage.charger();
    expect(local.journal.map((e) => e.n)).toEqual(j.entrees.map((_, i) => i));
    expect(verifierChaine(local.journal)).toEqual([]);
    expect(canonique(local.reponses)).toBe(canonique(s.reponses));
    expect(canonique(rejouer(local.journal))).toBe(canonique(local.reponses));
    expect(local.reponses.find((r) => r.rang === 3)?.reponse).toBe("ininterpretable");
    for (const e of local.journal) {
      expect(Number.isSafeInteger(e.horodatage_ms) && Number.isSafeInteger(e.t_mono_ms)).toBe(true);
      expect(e.session).toBe("0011223344556677");
    }
  });

  it("signale un échec d'écriture (une entrée déjà écrite, par un autre onglet)", async () => {
    const stockage = new StockageMemoire();
    const j1 = new Journal(stockage, [], "a", horloges);
    const j2 = new Journal(stockage, [], "b", horloges);
    let erreur: unknown = null;
    j2.surErreur = (e) => (erreur = e);
    await j1.consigner("ouverture", {});
    await expect(j2.consigner("ouverture", {})).rejects.toThrow();
    await j2.vider();
    expect(erreur).not.toBeNull();
  });
});

describe("reprise à partir du journal", () => {
  it("reconstruit réponses, présentation courante et droit de réouverture", async () => {
    const { j, s } = await lecture();
    const r = Session.depuisJournal(index(), j.entrees);
    expect(canonique(r.reponses)).toBe(canonique(s.reponses));
    expect(r.courante?.rang).toBe(4);
    // La recotation d'une réponse rouverte ne se rouvre plus.
    expect(r.peutRouvrir).toBe(false);
  });

  it("reprend une réouverture interrompue, avec la réponse précédente", async () => {
    const { j } = await lecture();
    const s = Session.depuisJournal(index(), j.entrees);
    const r4 = reponse(4, 1);
    s.enregistrer(r4);
    void j.consigner("validation", { reponse: r4 }, { reponse: r4 });
    s.rouvrir();
    await j.consigner("reouverture", { rang: 4 }, { supprimer: 4 });
    const reprise = Session.depuisJournal(index(), j.entrees);
    expect(reprise.rouverte).toBe(true);
    expect(reprise.courante?.rang).toBe(4);
    expect(reprise.precedenteRouverte?.rang).toBe(4);
  });

  it("refuse un journal qui ne suit pas le plan", async () => {
    const { j } = await lecture();
    const r6 = reponse(6, 2);
    await j.consigner("validation", { reponse: r6 }, { reponse: r6 });
    expect(() => Session.depuisJournal(index(), j.entrees)).toThrow();
  });
});

describe("export", () => {
  it("nomme le fichier ; l'entraînement s'exporte sous bloc00", () => {
    const d = new Date(2026, 11, 3, 9, 5);
    expect(nomExport("L2", 1, 0, d)).toBe("export_L2_phase1_bloc00_20261203-0905.json");
    expect(nomExport("CONS", 2, 12, d)).toBe("export_CONS_phase2_bloc12_20261203-0905.json");
  });

  it("contient ce qu'il faut et se vérifie", async () => {
    const { j, s } = await lecture();
    const x = exporter(j, s);
    expect(x.n_entrees).toBe(j.entrees.length);
    expect(x.empreinte_tete).toBe(j.tete);
    expect(Object.keys(x).sort()).toEqual(
      [
        "calibration", "commit_app", "empreinte_tete", "exporte_le", "format", "id_paquet", "journal",
        "lecteur", "n_entrees", "phase", "profil", "reponses", "sha256_paquet", "version_app",
      ].sort(),
    );
    expect(verifierExport(JSON.parse(JSON.stringify(x)))).toEqual([]);
  });

  it("refuse un export altéré", async () => {
    const { j, s } = await lecture();
    const base = exporter(j, s);
    const cas: [string, (x: Export) => void][] = [
      ["réponse modifiée", (x) => ((x.reponses[0] as ReponseEnregistree).reponse = "oui")],
      ["réponse retirée", (x) => x.reponses.pop()],
      ["entrée retirée", (x) => x.journal.pop()],
      ["n_entrees", (x) => (x.n_entrees += 1)],
      ["tête", (x) => (x.empreinte_tete = "0".repeat(64))],
      ["sha256", (x) => (x.sha256_paquet = "b".repeat(64))],
      ["lecteur", (x) => (x.lecteur = "L2")],
      ["format", (x) => (x.format = "autre")],
    ];
    for (const [nom, alterer] of cas) {
      const x = structuredClone(base);
      alterer(x);
      expect(verifierExport(x).length, nom).toBeGreaterThan(0);
    }
  });

  it("est revérifié par Python, et Python détecte une altération", async () => {
    const { j, s } = await lecture();
    const d = mkdtempSync(join(tmpdir(), "relec-export-"));
    dossiers.push(d);
    const f = join(d, "export_L1_phase1_bloc01_20261216-1000.json");
    writeFileSync(f, JSON.stringify(exporter(j, s), null, 1), "utf-8");
    const ok = executerPython("suivi/chaine.py", f);
    expect(ok.stdout).toContain("intègre");
    expect(ok.status).toBe(0);
    const x = JSON.parse(readFileSync(f, "utf-8")) as Export;
    (x.reponses[1] as ReponseEnregistree).artefact = true;
    writeFileSync(f, JSON.stringify(x), "utf-8");
    const ko = executerPython("suivi/chaine.py", f);
    expect(ko.status).toBe(1);
    expect(ko.stdout).toContain("rejeu du journal");
  });

  it("l'import n'accepte qu'une base vide ou dont la chaîne est un préfixe", async () => {
    const { j } = await lecture();
    const e = j.entrees as Entree[];
    expect(estPrefixe([], e)).toBe(true);
    expect(estPrefixe(e.slice(0, 4), e)).toBe(true);
    expect(estPrefixe(e, e.slice(0, 4))).toBe(false);
    const autre = await lecture();
    expect(estPrefixe(autre.j.entrees, e)).toBe(false);
  });
});

describe("SHA-256 du paquet", () => {
  it("par tranches, égal à hashlib", async () => {
    const dossier = inject("dossierInterop");
    const octets = readFileSync(join(dossier, NOM_PAQUET));
    const source = new Blob([octets]);
    const attendu = lireVerite(dossier).sha256_paquet;
    for (const tranche of [4 * 1024 * 1024, 65_536, 1000, 7]) {
      if (tranche === 7) {
        // Petite tranche sur un extrait seulement (le calcul serait long sur tout le paquet).
        const extrait = new Blob([octets.subarray(0, 5000)]);
        expect(await hacherSource(extrait, tranche)).toBe(await hacherSource(extrait));
        continue;
      }
      const lus: number[] = [];
      expect(await hacherSource(source, tranche, (n) => lus.push(n))).toBe(attendu);
      expect(lus.at(-1)).toBe(octets.length);
    }
  });

  it("égal à hashlib sur un fichier de plus de 4 Mo", async () => {
    const d = mkdtempSync(join(tmpdir(), "relec-sha-"));
    dossiers.push(d);
    const f = join(d, "gros.bin");
    const octets = new Uint8Array(9 * 1024 * 1024 + 17);
    for (let i = 0; i < octets.length; i++) octets[i] = (i * 2654435761) >>> 24;
    writeFileSync(f, octets);
    const r = executerPython(
      "-c",
      "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())",
      f,
    );
    expect(await hacherSource(new Blob([octets]))).toBe(r.stdout.trim());
  });
});
