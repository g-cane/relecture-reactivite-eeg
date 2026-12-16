// Stockage local (§ 6.7) : une base IndexedDB par lecteur et par paquet,
// `relecture_<code>_<id_paquet>`, avec trois magasins : journal (par numéro
// d'entrée), reponses (par rang) et meta (calibration, profil). Le signal n'y est
// jamais écrit. Une réponse et son entrée de journal s'écrivent dans la même
// transaction : l'une ne va pas sans l'autre.
import type { Entree } from "../journal/chaine";
import type { ReponseEnregistree } from "../session/session";

export interface Ecriture {
  entrees: readonly Entree[];
  reponses?: readonly ReponseEnregistree[];
  supprimer?: readonly number[];
  /** Remplace tout le contenu du journal et des réponses (import d'une sauvegarde). */
  remplacer?: boolean;
}

export interface DonneesLocales {
  journal: Entree[];
  reponses: ReponseEnregistree[];
  meta: Record<string, unknown>;
}

export interface Stockage {
  charger(): Promise<DonneesLocales>;
  ecrire(e: Ecriture): Promise<void>;
  ecrireMeta(cle: string, valeur: unknown): Promise<void>;
  fermer(): void;
}

export class ErreurStockage extends Error {}

export function nomBase(lecteur: string, idPaquet: string): string {
  return `relecture_${lecteur}_${idPaquet}`;
}

/** Stockage en mémoire : tests, et repli si IndexedDB est indisponible. */
export class StockageMemoire implements Stockage {
  journal: Entree[] = [];
  reponses = new Map<number, ReponseEnregistree>();
  meta: Record<string, unknown> = {};

  async charger(): Promise<DonneesLocales> {
    return {
      journal: structuredClone(this.journal),
      reponses: structuredClone([...this.reponses.values()].sort((a, b) => a.rang - b.rang)),
      meta: structuredClone(this.meta),
    };
  }

  async ecrire(e: Ecriture): Promise<void> {
    if (e.remplacer) {
      this.journal = [];
      this.reponses.clear();
    }
    for (const x of e.entrees) {
      if (x.n !== this.journal.length) throw new ErreurStockage("entrée de journal en double");
    }
    this.journal.push(...structuredClone(e.entrees));
    for (const rang of e.supprimer ?? []) this.reponses.delete(rang);
    for (const r of e.reponses ?? []) this.reponses.set(r.rang, structuredClone(r));
  }

  async ecrireMeta(cle: string, valeur: unknown): Promise<void> {
    this.meta[cle] = structuredClone(valeur);
  }

  fermer(): void {}
}

function requete<T>(r: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error ?? new ErreurStockage("échec IndexedDB"));
  });
}

function fin(t: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    t.oncomplete = () => resolve();
    t.onabort = () => reject(t.error ?? new ErreurStockage("transaction annulée"));
    t.onerror = () => reject(t.error ?? new ErreurStockage("échec IndexedDB"));
  });
}

export class StockageIndexedDB implements Stockage {
  readonly #db: IDBDatabase;

  private constructor(db: IDBDatabase) {
    this.#db = db;
  }

  static async ouvrir(nom: string): Promise<StockageIndexedDB> {
    const r = indexedDB.open(nom, 1);
    r.onupgradeneeded = () => {
      const db = r.result;
      db.createObjectStore("journal", { keyPath: "n" });
      db.createObjectStore("reponses", { keyPath: "rang" });
      db.createObjectStore("meta");
    };
    return new StockageIndexedDB(await requete(r));
  }

  async charger(): Promise<DonneesLocales> {
    const t = this.#db.transaction(["journal", "reponses", "meta"], "readonly");
    const [journal, reponses, cles, valeurs] = await Promise.all([
      requete(t.objectStore("journal").getAll() as IDBRequest<Entree[]>),
      requete(t.objectStore("reponses").getAll() as IDBRequest<ReponseEnregistree[]>),
      requete(t.objectStore("meta").getAllKeys()),
      requete(t.objectStore("meta").getAll()),
    ]);
    const meta: Record<string, unknown> = {};
    cles.forEach((k, i) => (meta[String(k)] = valeurs[i]));
    return { journal, reponses, meta };
  }

  async ecrire(e: Ecriture): Promise<void> {
    const t = this.#db.transaction(["journal", "reponses"], "readwrite");
    const fini = fin(t);
    const journal = t.objectStore("journal");
    const reponses = t.objectStore("reponses");
    if (e.remplacer) {
      journal.clear();
      reponses.clear();
    }
    // add (et non put) : une entrée déjà écrite, par exemple depuis un autre onglet,
    // fait échouer toute la transaction.
    for (const x of e.entrees) journal.add(x);
    for (const rang of e.supprimer ?? []) reponses.delete(rang);
    for (const r of e.reponses ?? []) reponses.put(r);
    await fini;
  }

  async ecrireMeta(cle: string, valeur: unknown): Promise<void> {
    const t = this.#db.transaction("meta", "readwrite");
    const fini = fin(t);
    t.objectStore("meta").put(valeur, cle);
    await fini;
  }

  fermer(): void {
    this.#db.close();
  }
}

/** Demande au navigateur de ne pas effacer la base (§ 6.7) ; renvoie la réponse. */
export async function demanderPersistance(): Promise<boolean> {
  try {
    return (await navigator.storage?.persist?.()) ?? false;
  } catch {
    return false;
  }
}

/**
 * Données d'un lecteur dans ce navigateur, communes à tous ses paquets (§ 6.1) :
 * profil, calibration, consignes validées. Base `relecture_lecteur_<code>`.
 */
export interface MetaLecteur {
  lire(): Promise<Record<string, unknown>>;
  ecrire(cle: string, valeur: unknown): Promise<void>;
  fermer(): void;
}

export function nomBaseLecteur(lecteur: string): string {
  return `relecture_lecteur_${lecteur}`;
}

export class MetaLecteurMemoire implements MetaLecteur {
  donnees: Record<string, unknown> = {};
  async lire(): Promise<Record<string, unknown>> {
    return structuredClone(this.donnees);
  }
  async ecrire(cle: string, valeur: unknown): Promise<void> {
    this.donnees[cle] = structuredClone(valeur);
  }
  fermer(): void {}
}

export class MetaLecteurIndexedDB implements MetaLecteur {
  readonly #db: IDBDatabase;

  private constructor(db: IDBDatabase) {
    this.#db = db;
  }

  static async ouvrir(nom: string): Promise<MetaLecteurIndexedDB> {
    const r = indexedDB.open(nom, 1);
    r.onupgradeneeded = () => r.result.createObjectStore("meta");
    return new MetaLecteurIndexedDB(await requete(r));
  }

  async lire(): Promise<Record<string, unknown>> {
    const t = this.#db.transaction("meta", "readonly");
    const [cles, valeurs] = await Promise.all([
      requete(t.objectStore("meta").getAllKeys()),
      requete(t.objectStore("meta").getAll()),
    ]);
    const meta: Record<string, unknown> = {};
    cles.forEach((k, i) => (meta[String(k)] = valeurs[i]));
    return meta;
  }

  async ecrire(cle: string, valeur: unknown): Promise<void> {
    const t = this.#db.transaction("meta", "readwrite");
    const fini = fin(t);
    t.objectStore("meta").put(valeur, cle);
    await fini;
  }

  fermer(): void {
    this.#db.close();
  }
}
