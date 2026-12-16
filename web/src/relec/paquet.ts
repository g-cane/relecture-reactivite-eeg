// Lecture d'un paquet chiffré .relec (CAHIER_DES_CHARGES.md, § 5 ; écriture :
// preparation/relec.py, qui décrit la disposition du fichier).
//
// À l'ouverture, seuls l'en-tête et l'index (bloc 0) sont lus. Chaque segment est
// lu ensuite à la demande par slice, puis déchiffré en mémoire : le fichier n'est
// jamais entièrement chargé. La clé dérivée est une CryptoKey non exportable.

import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex } from "@noble/hashes/utils.js";
import { normaliserMotDePasse } from "./motdepasse";

export const MAGIQUE = "RELEC1";
export const VERSION_FORMAT = "2";
export const KDF = "PBKDF2-SHA256";
export const ITERATIONS_MIN = 600_000;
export const OCTETS_IV = 12;
export const TAILLE_ENTETE_MAX = 4096;
export const VOIES = ["Fp1", "Fp2", "T3", "C3", "C4", "T4", "O1", "O2", "ECG"] as const;

/** Métadonnées d'un segment : ces clés, et aucune autre. */
const CLES_META = [
  "ecg_present",
  "echelles_uV",
  "fs",
  "i_t0",
  "n_total",
  "n_utile",
  "store_id",
  "voies",
];

const CLES_ENTETE = [
  "iterations",
  "kdf",
  "n_blocs_chiffres",
  "sel",
  "taille_bloc_chiffre",
  "version_format",
];

/** Ce dont on a besoin d'un File : sa taille et des tranches à la demande. */
export interface SourceOctets {
  readonly size: number;
  slice(debut: number, fin: number): Blob;
}

export interface Entete {
  version_format: string;
  kdf: string;
  iterations: number;
  sel: string;
  taille_bloc_chiffre: number;
  n_blocs_chiffres: number;
}

export interface LignePlan {
  rang: number;
  bloc: number;
  presentation_id: string;
  store_id: string;
  entrainement: boolean;
}

export interface Index {
  version_format: string;
  id_paquet: string;
  lecteur: string;
  phase: number;
  version_app_attendue: string;
  plan: LignePlan[];
  blocs: Record<string, number>;
  config_lecture: Record<string, unknown>;
  geometrie: { n_voies: number; n_total: number; taille_meta: number };
}

export interface MetaSegment {
  store_id: string;
  fs: number;
  voies: string[];
  ecg_present: boolean;
  echelles_uV: number[];
  i_t0: number;
  n_utile: number;
  n_total: number;
}

export interface Segment {
  meta: MetaSegment;
  /** int16, voie par voie : échantillon j de la voie k en [k × n_total + j]. */
  donnees: Int16Array<ArrayBuffer>;
  /** Met le signal déchiffré à zéro (à appeler quand on change de segment). */
  effacer(): void;
}

export type CodeErreur = "format" | "mot_de_passe" | "falsifie";

export class ErreurPaquet extends Error {
  readonly code: CodeErreur;
  constructor(code: CodeErreur, message: string) {
    super(message);
    this.name = "ErreurPaquet";
    this.code = code;
  }
}

const PETIT_BOUTISTE = new Uint8Array(new Uint16Array([1]).buffer)[0] === 1;

async function lireOctets(source: SourceOctets, debut: number, fin: number): Promise<Uint8Array<ArrayBuffer>> {
  const octets = new Uint8Array(await source.slice(debut, fin).arrayBuffer());
  if (octets.length !== fin - debut) throw new ErreurPaquet("format", "Paquet tronqué.");
  return octets;
}

function erreurFormat(): ErreurPaquet {
  return new ErreurPaquet("format", "Ce fichier n'est pas un paquet de relecture valide.");
}

function entierPositif(v: unknown): v is number {
  return typeof v === "number" && Number.isSafeInteger(v) && v > 0;
}

function base64VersOctets(b64: string): Uint8Array<ArrayBuffer> {
  const bin = atob(b64);
  const sortie = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) sortie[i] = bin.charCodeAt(i);
  return sortie;
}

/** Lit et valide le mot magique et l'en-tête en clair ; renvoie aussi leurs octets (AAD de l'index). */
export async function lireEntete(
  source: SourceOctets,
): Promise<{ entete: Entete; prefixe: Uint8Array<ArrayBuffer> }> {
  const n0 = MAGIQUE.length + 4;
  if (source.size < n0) throw erreurFormat();
  const debut = await lireOctets(source, 0, n0);
  if (new TextDecoder("ascii").decode(debut.subarray(0, MAGIQUE.length)) !== MAGIQUE) {
    throw erreurFormat();
  }
  const longueur = new DataView(debut.buffer, debut.byteOffset).getUint32(MAGIQUE.length, true);
  if (longueur > TAILLE_ENTETE_MAX || n0 + longueur > source.size) throw erreurFormat();
  const brut = await lireOctets(source, n0, n0 + longueur);
  let e: Record<string, unknown>;
  try {
    e = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(brut)) as Record<
      string,
      unknown
    >;
  } catch {
    throw erreurFormat();
  }
  if (
    typeof e !== "object" ||
    e === null ||
    Object.keys(e).sort().join(",") !== CLES_ENTETE.join(",") ||
    e.version_format !== VERSION_FORMAT ||
    e.kdf !== KDF ||
    !entierPositif(e.iterations) ||
    e.iterations < ITERATIONS_MIN ||
    typeof e.sel !== "string" ||
    !entierPositif(e.taille_bloc_chiffre) ||
    !entierPositif(e.n_blocs_chiffres)
  ) {
    throw erreurFormat();
  }
  const entete = e as unknown as Entete;
  if (source.size !== n0 + longueur + entete.n_blocs_chiffres * entete.taille_bloc_chiffre) {
    throw new ErreurPaquet("format", "Taille du paquet incohérente : fichier tronqué ou modifié.");
  }
  const prefixe = new Uint8Array(n0 + longueur);
  prefixe.set(debut, 0);
  prefixe.set(brut, n0);
  return { entete, prefixe };
}

/** Clé AES-256-GCM dérivée du mot de passe normalisé, non exportable, pour déchiffrer seulement. */
export async function deriverCle(
  motDePasseNormalise: string,
  sel: Uint8Array<ArrayBuffer>,
  iterations: number,
): Promise<CryptoKey> {
  const base = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(motDePasseNormalise),
    "PBKDF2",
    false,
    ["deriveKey"],
  );
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", hash: "SHA-256", salt: sel, iterations },
    base,
    { name: "AES-GCM", length: 256 },
    false,
    ["decrypt"],
  );
}

async function dechiffrer(
  cle: CryptoKey,
  bloc: Uint8Array<ArrayBuffer>,
  aad: Uint8Array<ArrayBuffer>,
): Promise<ArrayBuffer> {
  return crypto.subtle.decrypt(
    {
      name: "AES-GCM",
      iv: bloc.subarray(0, OCTETS_IV),
      additionalData: aad,
      tagLength: 128,
    },
    cle,
    bloc.subarray(OCTETS_IV),
  );
}

function aadSegment(idPaquet: string, numero: number): Uint8Array<ArrayBuffer> {
  const id = new TextEncoder().encode(idPaquet);
  const aad = new Uint8Array(id.length + 4);
  aad.set(id, 0);
  new DataView(aad.buffer).setUint32(id.length, numero, false);
  return aad;
}

function lireJsonPrefixe(clair: ArrayBuffer): unknown {
  const n = new DataView(clair).getUint32(0, true);
  if (4 + n > clair.byteLength) throw erreurFormat();
  return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(new Uint8Array(clair, 4, n)));
}

function validerIndex(v: unknown, nBlocs: number): Index {
  const i = v as Index;
  const g = i?.geometrie;
  if (
    typeof i !== "object" ||
    i === null ||
    i.version_format !== VERSION_FORMAT ||
    typeof i.id_paquet !== "string" ||
    !Array.isArray(i.plan) ||
    typeof i.blocs !== "object" ||
    !g ||
    g.n_voies !== VOIES.length ||
    !entierPositif(g.n_total) ||
    !entierPositif(g.taille_meta)
  ) {
    throw erreurFormat();
  }
  const numeros = Object.values(i.blocs);
  if (numeros.some((k) => !entierPositif(k) || k >= nBlocs) || new Set(numeros).size !== numeros.length) {
    throw erreurFormat();
  }
  return i;
}

export class Paquet {
  readonly entete: Entete;
  readonly index: Index;
  /** SHA-256 de l'index déchiffré : le déverrouillage doit retrouver le même. */
  readonly empreinteIndex: string;
  readonly #source: SourceOctets;
  #cle: CryptoKey | null;
  readonly #debutBlocs: number;

  constructor(
    source: SourceOctets,
    entete: Entete,
    index: Index,
    cle: CryptoKey,
    debut: number,
    empreinteIndex: string,
  ) {
    this.#source = source;
    this.entete = entete;
    this.index = index;
    this.#cle = cle;
    this.#debutBlocs = debut;
    this.empreinteIndex = empreinteIndex;
  }

  get verrouille(): boolean {
    return this.#cle === null;
  }

  /** Oublie la clé dérivée (§ 6.5) : plus aucun segment ne se lit avant le déverrouillage. */
  verrouiller(): void {
    this.#cle = null;
  }

  /**
   * Redérive la clé à partir du mot de passe et redéchiffre l'index, qui doit être
   * exactement celui de l'ouverture. Lève ErreurPaquet sinon ; le paquet reste verrouillé.
   */
  async deverrouiller(saisie: string): Promise<void> {
    const p = await ouvrirPaquet(this.#source, saisie);
    if (p.empreinteIndex !== this.empreinteIndex) {
      throw new ErreurPaquet("falsifie", "Ce paquet n'est plus celui qui était ouvert.");
    }
    this.#cle = p.#cle;
  }

  /** Lit et déchiffre un segment ; refuse un bloc déplacé, modifié ou d'un autre paquet. */
  async lireSegment(storeId: string): Promise<Segment> {
    if (!Object.hasOwn(this.index.blocs, storeId)) {
      throw new ErreurPaquet("format", "Segment absent du paquet.");
    }
    if (this.#cle === null) throw new ErreurPaquet("mot_de_passe", "Paquet verrouillé.");
    const cle = this.#cle;
    const numero = this.index.blocs[storeId] as number;
    const t = this.entete.taille_bloc_chiffre;
    const debut = this.#debutBlocs + numero * t;
    const bloc = await lireOctets(this.#source, debut, debut + t);
    let clair: ArrayBuffer;
    try {
      clair = await dechiffrer(cle, bloc, aadSegment(this.index.id_paquet, numero));
    } catch {
      throw new ErreurPaquet("falsifie", "Segment illisible : paquet modifié ou corrompu.");
    }
    const effacer = () => new Uint8Array(clair).fill(0);
    const { n_total, taille_meta, n_voies } = this.index.geometrie;
    let meta: MetaSegment;
    try {
      meta = lireJsonPrefixe(clair) as MetaSegment;
    } catch {
      effacer();
      throw erreurFormat();
    }
    if (
      typeof meta !== "object" ||
      meta === null ||
      Object.keys(meta).sort().join(",") !== [...CLES_META].sort().join(",") ||
      meta.store_id !== storeId ||
      meta.n_total !== n_total ||
      clair.byteLength !== taille_meta + 2 * n_voies * n_total ||
      !PETIT_BOUTISTE
    ) {
      effacer();
      throw new ErreurPaquet("falsifie", "Segment incohérent avec l'index du paquet.");
    }
    return { meta, donnees: new Int16Array(clair, taille_meta, n_voies * n_total), effacer };
  }
}

/** Ouvre un paquet : en-tête, dérivation de la clé et déchiffrement de l'index seulement. */
export async function ouvrirPaquet(source: SourceOctets, saisie: string): Promise<Paquet> {
  const mdp = normaliserMotDePasse(saisie);
  if (mdp === null) {
    throw new ErreurPaquet(
      "mot_de_passe",
      "Mot de passe invalide : 16 caractères attendus (tirets et espaces facultatifs).",
    );
  }
  const { entete, prefixe } = await lireEntete(source);
  let sel: Uint8Array<ArrayBuffer>;
  try {
    sel = base64VersOctets(entete.sel);
  } catch {
    throw erreurFormat();
  }
  const cle = await deriverCle(mdp, sel, entete.iterations);
  const t = entete.taille_bloc_chiffre;
  const bloc0 = await lireOctets(source, prefixe.length, prefixe.length + t);
  let clair: ArrayBuffer;
  try {
    clair = await dechiffrer(cle, bloc0, prefixe);
  } catch {
    throw new ErreurPaquet("mot_de_passe", "Mot de passe incorrect.");
  }
  let index: Index;
  let empreinteIndex: string;
  try {
    empreinteIndex = bytesToHex(sha256(new Uint8Array(clair)));
    index = validerIndex(lireJsonPrefixe(clair), entete.n_blocs_chiffres);
  } finally {
    new Uint8Array(clair).fill(0);
  }
  return new Paquet(source, entete, index, cle, prefixe.length, empreinteIndex);
}
