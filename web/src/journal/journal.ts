// Journal persistant : chaque action est scellée dans la chaîne (chaine.ts) puis
// écrite dans le stockage local, dans l'ordre. Une réponse (ou sa suppression par
// réouverture) s'écrit dans la même transaction que son entrée.
import type { ReponseEnregistree } from "../session/session";
import type { Stockage } from "../stockage/stockage";
import { type Entree, sceller, tete, type TypeEntree } from "./chaine";

export interface Horloges {
  /** Horodatage, en ms depuis l'époque Unix. */
  maintenant: () => number;
  /** Temps monotone de la page (performance.now()), en ms. */
  mono: () => number;
}

const HORLOGES: Horloges = { maintenant: () => Date.now(), mono: () => performance.now() };

export interface Effets {
  reponse?: ReponseEnregistree;
  supprimer?: number;
}

export class Journal {
  readonly session: string;
  readonly #stockage: Stockage;
  readonly #entrees: Entree[];
  readonly #horloges: Horloges;
  #file: Promise<void> = Promise.resolve();
  #erreur: unknown = null;
  surErreur: ((e: unknown) => void) | null = null;

  constructor(stockage: Stockage, entrees: readonly Entree[], session: string, h = HORLOGES) {
    this.#stockage = stockage;
    this.#entrees = [...entrees];
    this.session = session;
    this.#horloges = h;
  }

  get entrees(): readonly Entree[] {
    return this.#entrees;
  }

  get tete(): string {
    return tete(this.#entrees);
  }

  get erreur(): unknown {
    return this.#erreur;
  }

  /** Scelle l'entrée tout de suite et l'écrit dans l'ordre ; la promesse suit l'écriture. */
  consigner(type: TypeEntree, details: Record<string, unknown>, effets: Effets = {}): Promise<void> {
    const e = sceller({
      n: this.#entrees.length,
      session: this.session,
      horodatage_ms: Math.round(this.#horloges.maintenant()),
      t_mono_ms: Math.round(this.#horloges.mono()),
      type,
      details,
      empreinte_precedente: this.tete,
    });
    this.#entrees.push(e);
    const ecriture = this.#file.then(() =>
      this.#stockage.ecrire({
        entrees: [e],
        reponses: effets.reponse ? [effets.reponse] : [],
        supprimer: effets.supprimer !== undefined ? [effets.supprimer] : [],
      }),
    );
    this.#file = ecriture.catch((err: unknown) => {
      if (this.#erreur === null) {
        this.#erreur = err;
        this.surErreur?.(err);
      }
    });
    return ecriture;
  }

  /** Attend que toutes les écritures en cours soient faites. */
  async vider(): Promise<void> {
    await this.#file;
  }
}
