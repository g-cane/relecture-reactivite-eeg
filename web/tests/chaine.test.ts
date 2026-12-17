// Journal chaîné (§ 6.7) : JSON canonique et empreintes identiques en TypeScript et
// en Python, dans les deux sens (suivi/chaine.py).
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex } from "@noble/hashes/utils.js";
import { afterAll, describe, expect, inject, it } from "vitest";
import { canonique, ErreurCanonique, octetsCanoniques } from "../src/journal/canonique";
import { EMPREINTE_ORIGINE, type Entree, sceller, tete, verifierChaine } from "../src/journal/chaine";
import { rejouer } from "../src/journal/rejeu";
import { executerPython } from "./outils/paquet_interop";

interface ChainePython {
  objets: { valeur: unknown; canonique: string; sha256: string }[];
  journal: Entree[];
  rejeu: unknown[];
}

const python = (): ChainePython =>
  JSON.parse(readFileSync(join(inject("dossierChaine"), "chaine_python.json"), "utf-8")) as ChainePython;

export const TEXTES_DELICATS = [
  "accents : é è à ç ù ô Œ",
  "émoji : \u{1f9e0}⚡ \u{1f469}\u{1f3fd}‍⚕️",
  'guillemets " et barre \\ et oblique /',
  "contrôles : \u0000 \u0001 \t \n \r \b \f \u001f \u007f",
  "séparateurs     et espace insécable !",
  "日本語 et ‮droite à gauche‬",
];

/** Petite chaîne scellée par l'application, avec des textes délicats. */
export function chaineTs(): Entree[] {
  const entrees: Entree[] = [];
  const contenus: [Entree["type"], Record<string, unknown>][] = [
    ["ouverture", { lecteur: "L2", id_paquet: "cd34", version_app: "0.1.0", commit_app: "inconnu" }],
    ["filtres", { rang: 1, passe_haut_mHz: 160, passe_bas_mHz: 35000, coupe_bande: false }],
    ["navigation", { rang: 1, action: "demi_page", debut_ms: -2500 }],
    ...TEXTES_DELICATS.map(
      (t, i): [Entree["type"], Record<string, unknown>] => [
        "validation",
        { reponse: { rang: i + 1, autre_texte: t, artefact: i % 2 === 0, types: [true, null, -3] } },
      ],
    ),
    ["reouverture", { rang: TEXTES_DELICATS.length }],
  ];
  for (const [type, details] of contenus) {
    entrees.push(
      sceller({
        n: entrees.length,
        session: "fedcba9876543210",
        horodatage_ms: 1_765_432_100_000 + entrees.length,
        t_mono_ms: 10 * entrees.length,
        type,
        details,
        empreinte_precedente: tete(entrees),
      }),
    );
  }
  return entrees;
}

const dossiers: string[] = [];
function ecrireTemp(nom: string, contenu: unknown): string {
  const d = mkdtempSync(join(tmpdir(), "relec-chaine-ts-"));
  dossiers.push(d);
  const f = join(d, nom);
  writeFileSync(f, JSON.stringify(contenu, null, 1), "utf-8");
  return f;
}
afterAll(() => {
  for (const d of dossiers) rmSync(d, { recursive: true, force: true });
});

describe("JSON canonique", () => {
  it("donne les mêmes octets et le même SHA-256 que Python", () => {
    const { objets } = python();
    expect(objets.length).toBeGreaterThan(10);
    for (const o of objets) {
      expect(canonique(o.valeur)).toBe(o.canonique);
      expect(bytesToHex(sha256(octetsCanoniques(o.valeur)))).toBe(o.sha256);
    }
  });

  it("trie les clés et n'ajoute aucun espace", () => {
    expect(canonique({ b: 1, a: { d: [1, 2], c: "é" } })).toBe('{"a":{"c":"é","d":[1,2]},"b":1}');
  });

  it("refuse ce qui n'aurait pas les mêmes octets en Python", () => {
    for (const v of [1.5, Number.NaN, Number.POSITIVE_INFINITY, 2 ** 60, { "clé": 1 }, { "a-b": 1 },
      { a: undefined }, "\ud800", "a\udc00b", () => 1, BigInt(1)]) {
      expect(() => canonique(v), String(v)).toThrow(ErreurCanonique);
    }
  });
});

describe("chaîne d'empreintes", () => {
  it("vérifie une chaîne scellée par Python et la rejoue comme Python", () => {
    const { journal, rejeu } = python();
    expect(verifierChaine(journal)).toEqual([]);
    expect(canonique(rejouer(journal))).toBe(canonique(rejeu));
    expect(journal[0]?.empreinte_precedente).toBe(EMPREINTE_ORIGINE);
  });

  it("une chaîne scellée par l'application est vérifiée par Python", () => {
    const f = ecrireTemp("chaine_ts.json", chaineTs());
    const r = executerPython("suivi/chaine.py", f);
    expect(r.stderr).toBe("");
    expect(r.stdout).toContain("intègre");
    expect(r.status).toBe(0);
  });

  it("Python détecte une altération faite après coup", () => {
    const c = chaineTs();
    (c[4]?.details.reponse as { autre_texte: string }).autre_texte = "modifié";
    const r = executerPython("suivi/chaine.py", ecrireTemp("chaine_alteree.json", c));
    expect(r.status).toBe(1);
    expect(r.stdout).toContain("entrée 4 : empreinte incorrecte");
  });

  it("détecte une modification, une suppression, une permutation, un ajout en tête", () => {
    const base = chaineTs();
    expect(verifierChaine(base)).toEqual([]);

    const modifiee = structuredClone(base);
    (modifiee[2] as Entree).details.debut_ms = 0;
    expect(verifierChaine(modifiee)).toContain("entrée 2 : empreinte incorrecte");

    const supprimee = base.filter((_, i) => i !== 3);
    expect(verifierChaine(supprimee).length).toBeGreaterThan(0);

    const permutee = [base[0], base[2], base[1], ...base.slice(3)] as Entree[];
    expect(verifierChaine(permutee).length).toBeGreaterThan(0);

    // Réécrire toute la fin de la chaîne change l'empreinte de tête.
    const reecrite = structuredClone(base);
    (reecrite[1] as Entree).details.coupe_bande = true;
    for (let i = 1; i < reecrite.length; i++) {
      const e = reecrite[i] as Entree;
      reecrite[i] = sceller({ ...e, empreinte_precedente: (reecrite[i - 1] as Entree).empreinte });
    }
    expect(verifierChaine(reecrite)).toEqual([]);
    expect(tete(reecrite)).not.toBe(tete(base));

    const sansOuverture = base.slice(1).map((e, i) => ({ ...e, n: i }));
    expect(verifierChaine(sansOuverture)).toContain("la chaîne ne commence pas par une entrée d'ouverture");
  });

  it("rejoue validations et réouvertures", () => {
    const c = chaineTs();
    const r = rejouer(c);
    expect(r.map((x) => x.rang)).toEqual([1, 2, 3, 4, 5]);
  });
});
