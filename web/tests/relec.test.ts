// Paquet .relec : interopérabilité Python → WebCrypto, mot de passe, falsifications (§ 5 et § 9).
import { createHash } from "node:crypto";
import { openAsBlob } from "node:fs";
import { join } from "node:path";
import { beforeAll, describe, expect, inject, it } from "vitest";
import { normaliserMotDePasse } from "../src/relec/motdepasse";
import {
  deriverCle,
  ErreurPaquet,
  lireEntete,
  ouvrirPaquet,
  type SourceOctets,
  VOIES,
} from "../src/relec/paquet";
import { lireVerite, NOM_PAQUET, type VeriteInterop } from "./outils/paquet_interop";

let blob: Blob;
let verite: VeriteInterop;

beforeAll(async () => {
  const dossier = inject("dossierInterop");
  blob = await openAsBlob(join(dossier, NOM_PAQUET));
  verite = lireVerite(dossier);
});

function sha256(d: Int16Array): string {
  return createHash("sha256")
    .update(new Uint8Array(d.buffer, d.byteOffset, d.byteLength))
    .digest("hex");
}

async function rejet(promesse: Promise<unknown>): Promise<ErreurPaquet> {
  try {
    await promesse;
  } catch (e) {
    expect(e).toBeInstanceOf(ErreurPaquet);
    return e as ErreurPaquet;
  }
  throw new Error("aucune erreur levée");
}

describe("mot de passe", () => {
  it.each([
    "ABCD-EFGH-JKLM-NPQR",
    "abcdefghjklmnpqr",
    " abcd efgh\tjklm–npqr\n",
    "aBcD-eFgH jKlMnPqR",
  ])("normalise %j", (saisie) => {
    expect(normaliserMotDePasse(saisie)).toBe("ABCDEFGHJKLMNPQR");
  });

  it.each(["ABCD-EFGH-JKLM", "ABCD-EFGH-JKLM-NPQ0", "ABCD-EFGH-JKLM-NPQRS", "abcd-efgh-jklm-npqI"])(
    "refuse %j",
    (saisie) => {
      expect(normaliserMotDePasse(saisie)).toBeNull();
    },
  );
});

describe("interopérabilité Python → WebCrypto", () => {
  it("déchiffre l'index et tous les segments, au bit près", async () => {
    const saisie = verite.mot_de_passe.toLowerCase().replaceAll("-", " ");
    const p = await ouvrirPaquet(blob, saisie);
    expect(p.index.lecteur).toBe(verite.lecteur);
    expect(p.index.phase).toBe(verite.phase);
    expect(p.index.plan).toEqual(verite.plan);
    expect(p.entete.n_blocs_chiffres).toBe(verite.n_blocs_chiffres);
    expect(Object.keys(p.index.blocs).sort()).toEqual(Object.keys(verite.segments).sort());
    for (const [sid, attendu] of Object.entries(verite.segments)) {
      const s = await p.lireSegment(sid);
      expect(sha256(s.donnees)).toBe(attendu.sha256);
      expect(s.donnees.length).toBe(VOIES.length * attendu.n_total);
      expect(s.meta.voies).toEqual([...VOIES]);
      expect(s.meta).toMatchObject({
        store_id: sid,
        ecg_present: attendu.ecg_present,
        echelles_uV: attendu.echelles_uV,
        i_t0: attendu.i_t0,
        n_utile: attendu.n_utile,
      });
      expect(Object.keys(s.meta).sort()).toEqual(
        ["ecg_present", "echelles_uV", "fs", "i_t0", "n_total", "n_utile", "store_id", "voies"].sort(),
      );
      s.effacer();
      expect(s.donnees.every((v) => v === 0)).toBe(true);
    }
  });

  it("ne lit que l'en-tête et l'index à l'ouverture", async () => {
    let lus = 0;
    const source: SourceOctets = {
      size: blob.size,
      slice(debut, fin) {
        lus += fin - debut;
        return blob.slice(debut, fin);
      },
    };
    const p = await ouvrirPaquet(source, verite.mot_de_passe);
    expect(lus).toBeLessThanOrEqual(10 + 4096 + p.entete.taille_bloc_chiffre);
    lus = 0;
    await p.lireSegment(Object.keys(p.index.blocs)[0] as string);
    expect(lus).toBe(p.entete.taille_bloc_chiffre);
  });

  it("dérive une clé non exportable, pour déchiffrer seulement", async () => {
    const cle = await deriverCle("ABCDEFGHJKLMNPQR", new Uint8Array(16), 600_000);
    expect(cle.extractable).toBe(false);
    expect(cle.usages).toEqual(["decrypt"]);
  });
});

describe("refus propres", () => {
  it("mot de passe incorrect", async () => {
    const autre = verite.mot_de_passe.startsWith("A") ? "B" : "A";
    const e = await rejet(ouvrirPaquet(blob, autre + verite.mot_de_passe.slice(1)));
    expect(e.code).toBe("mot_de_passe");
    expect(e.message).toBe("Mot de passe incorrect.");
  });

  it("mot de passe mal formé, avant toute dérivation", async () => {
    const e = await rejet(ouvrirPaquet(blob, "trop court"));
    expect(e.code).toBe("mot_de_passe");
  });

  it("fichier qui n'est pas un paquet", async () => {
    const e = await rejet(ouvrirPaquet(new Blob([new Uint8Array(200)]), verite.mot_de_passe));
    expect(e.code).toBe("format");
  });

  it("fichier tronqué", async () => {
    const e = await rejet(ouvrirPaquet(blob.slice(0, blob.size - 1), verite.mot_de_passe));
    expect(e.code).toBe("format");
  });

  it("blocs intervertis : les deux segments sont refusés, les autres restent lisibles", async () => {
    const { prefixe } = await lireEntete(blob);
    const t = verite.taille_bloc_chiffre;
    const d = prefixe.length;
    const b = (k: number) => blob.slice(d + k * t, d + (k + 1) * t);
    const falsifie = new Blob([blob.slice(0, d + t), b(2), b(1), blob.slice(d + 3 * t)]);
    const p = await ouvrirPaquet(falsifie, verite.mot_de_passe);
    const sid = (k: number) =>
      Object.entries(p.index.blocs).find(([, n]) => n === k)?.[0] as string;
    expect((await rejet(p.lireSegment(sid(1)))).code).toBe("falsifie");
    expect((await rejet(p.lireSegment(sid(2)))).code).toBe("falsifie");
    await p.lireSegment(sid(3));
  });

  it("un octet modifié dans un segment", async () => {
    const { prefixe } = await lireEntete(blob);
    const t = verite.taille_bloc_chiffre;
    const octets = new Uint8Array(await blob.arrayBuffer());
    const i = prefixe.length + 2 * t + 50;
    octets[i] = (octets[i] ?? 0) ^ 1;
    const p = await ouvrirPaquet(new Blob([octets]), verite.mot_de_passe);
    const sid = Object.entries(p.index.blocs).find(([, n]) => n === 2)?.[0] as string;
    expect((await rejet(p.lireSegment(sid))).code).toBe("falsifie");
  });

  it("en-tête en clair modifié (même contenu, autres octets) : index illisible", async () => {
    const octets = new Uint8Array(await blob.arrayBuffer());
    const n = new DataView(octets.buffer).getUint32(6, true);
    const texte = new TextDecoder().decode(octets.subarray(10, 10 + n));
    const inverse = JSON.stringify(Object.fromEntries(Object.entries(JSON.parse(texte)).reverse()));
    expect(inverse.length).toBe(n);
    octets.set(new TextEncoder().encode(inverse), 10);
    const e = await rejet(ouvrirPaquet(new Blob([octets]), verite.mot_de_passe));
    expect(e.code).toBe("mot_de_passe");
  });
});

describe("verrouillage (§ 6.5)", () => {
  it("clé oubliée, puis redérivée ; l'index est revérifié ; un mauvais mot de passe ne perd rien", async () => {
    const p = await ouvrirPaquet(blob, verite.mot_de_passe);
    const id = verite.plan[0] as { store_id: string };
    const avant = sha256((await p.lireSegment(id.store_id)).donnees);
    p.verrouiller();
    expect(p.verrouille).toBe(true);
    await rejet(p.lireSegment(id.store_id));
    const autre = verite.mot_de_passe.startsWith("A") ? "B" : "A";
    const e = await rejet(p.deverrouiller(autre + verite.mot_de_passe.slice(1)));
    expect(e.code).toBe("mot_de_passe");
    expect(p.verrouille).toBe(true);
    await p.deverrouiller(verite.mot_de_passe.toLowerCase());
    expect(p.verrouille).toBe(false);
    expect(sha256((await p.lireSegment(id.store_id)).donnees)).toBe(avant);
  });

  it("refuse un autre paquet sous le même mot de passe (index différent)", async () => {
    const p = await ouvrirPaquet(blob, verite.mot_de_passe);
    // Même fichier, mais l'empreinte d'index attendue ne correspond plus.
    Object.defineProperty(p, "empreinteIndex", { value: "0".repeat(64) });
    p.verrouiller();
    const e = await rejet(p.deverrouiller(verite.mot_de_passe));
    expect(e.code).toBe("falsifie");
    expect(p.verrouille).toBe(true);
  });
});
