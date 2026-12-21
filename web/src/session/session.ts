// Déroulement de la lecture (§ 6.5) : ordre du plan, enregistrement des réponses,
// fins de bloc, réouverture de la dernière cotation (une fois, et jamais après
// l'écran de fin de bloc). L'état se reconstruit en rejouant le journal.
import type { Reponse } from "../cotation/regles";
import type { Entree } from "../journal/chaine";
import type { Index, LignePlan } from "../relec/paquet";
import type { ReglageFiltres } from "../signal/filtres";

/** Filtres en entiers (mHz) : aucun nombre à virgule dans ce qui est haché. */
export interface FiltresEnregistres {
  passe_haut_mHz: number;
  passe_bas_mHz: number;
  coupe_bande: boolean;
}

export function filtresEnregistres(f: ReglageFiltres): FiltresEnregistres {
  return {
    passe_haut_mHz: Math.round(f.passeHautHz * 1000),
    passe_bas_mHz: Math.round(f.passeBasHz * 1000),
    coupe_bande: f.coupeBande,
  };
}

/**
 * Une réponse, avec les champs du § 6.7, toute en entiers : instants en ms depuis
 * l'époque Unix, durée active en ms (cumulée sur toutes les sessions où la présentation
 * a été affichée), page en s, sensibilité en µV/mm.
 */
export interface ReponseEnregistree {
  lecteur: string;
  phase: number;
  bloc: number;
  rang: number;
  presentation_id: string;
  store_id: string;
  entrainement: boolean;
  reponse: Reponse;
  type_acceleration: boolean;
  type_ralentissement: boolean;
  type_sirpids: boolean;
  type_autre: boolean;
  autre_texte: string;
  artefact: boolean;
  t_affichage_ms: number;
  t_validation_ms: number;
  duree_active_ms: number;
  /** Sessions (ouvertures de l'application) pendant lesquelles la présentation a été affichée. */
  n_sessions: number;
  n_pages_vues: number;
  longueur_page_finale: number;
  /** Base de temps à la validation, en millièmes de mm/s (entiers seulement). */
  mm_par_s_final_milliemes: number | null;
  sensibilite_finale: number;
  filtres_finaux: FiltresEnregistres;
  rouverte: boolean;
  version_app: string;
  sha256_paquet: string;
}

/**
 * Affichages de la présentation `rang` depuis sa dernière validation ou réouverture
 * (tous, s'il n'y en a pas) : ceux de la lecture en cours, sur toutes les sessions.
 */
export function affichagesEnCours(entrees: readonly Entree[], rang: number): Entree[] {
  let debut = 0;
  entrees.forEach((e, i) => {
    const r = e.type === "validation" ? (e.details.reponse as { rang?: number } | undefined)?.rang : e.details.rang;
    if ((e.type === "validation" || e.type === "reouverture") && r === rang) debut = i + 1;
  });
  return entrees.slice(debut).filter((e) => e.type === "affichage" && e.details.rang === rang);
}

export interface Issue {
  finBloc: boolean;
  finPlan: boolean;
}

export class Session {
  readonly index: Index;
  readonly plan: readonly LignePlan[];
  readonly #reponses = new Map<number, ReponseEnregistree>();
  /** Rang rouvert par Ctrl+Z, en cours de recotation. */
  #rouvert: number | null = null;
  /** Dernière réponse validée, si elle peut encore être rouverte. */
  #rouvrable: number | null = null;
  #precedente: ReponseEnregistree | null = null;

  constructor(index: Index, reponses: readonly ReponseEnregistree[] = []) {
    this.index = index;
    this.plan = [...index.plan].sort((a, b) => a.rang - b.rang);
    for (const r of reponses) this.#reponses.set(r.rang, r);
  }

  /**
   * Reconstruit l'état (réponses, réouverture en cours, dernière cotation rouvrable)
   * en rejouant les validations et réouvertures du journal. Lève une erreur si le
   * journal ne suit pas l'ordre du plan.
   */
  static depuisJournal(index: Index, entrees: readonly Entree[]): Session {
    const s = new Session(index);
    for (const e of entrees) {
      if (e.type === "validation") s.enregistrer(e.details.reponse as ReponseEnregistree);
      else if (e.type === "reouverture") {
        const rang = e.details.rang as number;
        if (s.#rouvrable !== rang || s.rouvrir() === null) {
          throw new Error("réouverture incohérente dans le journal");
        }
      }
    }
    return s;
  }

  /** Réponse rouverte et pas encore recotée (pour recharger le panneau). */
  get precedenteRouverte(): ReponseEnregistree | null {
    return this.#precedente;
  }

  get reponses(): ReponseEnregistree[] {
    return [...this.#reponses.values()].sort((a, b) => a.rang - b.rang);
  }

  /** Présentation à afficher : la rouverte, sinon la première sans réponse. */
  get courante(): LignePlan | null {
    if (this.#rouvert !== null) return this.plan.find((l) => l.rang === this.#rouvert) ?? null;
    return this.plan.find((l) => !this.#reponses.has(l.rang)) ?? null;
  }

  get rouverte(): boolean {
    return this.#rouvert !== null;
  }

  reponseDe(rang: number): ReponseEnregistree | undefined {
    return this.#reponses.get(rang);
  }

  memeBloc(l: LignePlan): LignePlan[] {
    return this.plan.filter((x) => x.bloc === l.bloc);
  }

  get nBlocs(): number {
    return Math.max(...this.plan.map((l) => l.bloc));
  }

  get nFaites(): number {
    return this.#reponses.size;
  }

  /** Blocs (hors entraînement) dont toutes les présentations sont cotées. */
  get blocsTermines(): number {
    const blocs = new Set(this.plan.filter((l) => !l.entrainement).map((l) => l.bloc));
    return [...blocs].filter((b) =>
      this.plan.filter((l) => l.bloc === b).every((l) => this.#reponses.has(l.rang)),
    ).length;
  }

  get nRestantes(): number {
    return this.plan.length - this.#reponses.size;
  }

  #finDeBloc(l: LignePlan): boolean {
    return this.memeBloc(l).every((x) => this.#reponses.has(x.rang));
  }

  enregistrer(r: ReponseEnregistree): Issue {
    const l = this.courante;
    if (!l || l.rang !== r.rang) throw new Error("réponse hors de l'ordre du plan");
    const etaitRouverte = this.#rouvert !== null;
    this.#reponses.set(r.rang, r);
    this.#rouvert = null;
    this.#precedente = null;
    const finBloc = this.#finDeBloc(l);
    this.#rouvrable = etaitRouverte || finBloc ? null : r.rang;
    return { finBloc, finPlan: this.courante === null };
  }

  get peutRouvrir(): boolean {
    return this.#rouvrable !== null && this.#rouvert === null;
  }

  /** Rouvre la dernière cotation validée ; renvoie la réponse à recharger. */
  rouvrir(): ReponseEnregistree | null {
    if (!this.peutRouvrir) return null;
    const rang = this.#rouvrable as number;
    const r = this.#reponses.get(rang) ?? null;
    this.#reponses.delete(rang);
    this.#rouvert = rang;
    this.#rouvrable = null;
    this.#precedente = r;
    return r;
  }
}
