// Du segment déchiffré aux dérivations filtrées (§ 6.3). Le filtre s'applique à
// tout l'extrait (± marge), voie par voie ; les dérivations sont ensuite des
// différences (opérations linéaires : l'ordre est indifférent).
import type { Segment } from "../relec/paquet";
import { cleReglage, filtrer, type ReglageFiltres } from "../signal/filtres";
import { deriver, MONTAGES, VOIES, type Derivation } from "../signal/montages";

export interface LigneTrace {
  derivation: Derivation;
  valeursUv: Float64Array;
}

export interface GroupeTraces {
  nom: string;
  lignes: LigneTrace[];
}

export interface SignalPrepare {
  groupes: GroupeTraces[];
  fs: number;
  /** Indice de l'échantillon à t = 0 (début de la stimulation). */
  iT0: number;
  dureeStimS: number;
  nUtile: number;
}

export function voiesEnUv(s: Segment): Float64Array[] {
  const { n_total, n_utile, echelles_uV, voies } = s.meta;
  if (voies.length !== VOIES.length || voies.some((v, k) => v !== VOIES[k])) {
    throw new Error("voies inattendues dans le segment");
  }
  return VOIES.map((_, k) => {
    const x = new Float64Array(n_utile);
    const e = echelles_uV[k] as number;
    const debut = k * n_total;
    for (let j = 0; j < n_utile; j++) x[j] = (s.donnees[debut + j] as number) * e;
    return x;
  });
}

/** Prépare les traces d'un segment ; les résultats sont gardés par réglage de filtres. */
export class PreparateurSignal {
  readonly #brut: Float64Array[];
  readonly #ecg: boolean;
  readonly #meta: Segment["meta"];
  readonly #cache = new Map<string, SignalPrepare>();

  constructor(segment: Segment) {
    this.#brut = voiesEnUv(segment);
    this.#ecg = segment.meta.ecg_present;
    this.#meta = segment.meta;
  }

  preparer(r: ReglageFiltres): SignalPrepare {
    const cle = cleReglage(r);
    const deja = this.#cache.get(cle);
    if (deja) return deja;
    const filtres = this.#brut.map((x, k) => (k === 8 && !this.#ecg ? x : filtrer(r, x)));
    const groupes = MONTAGES.filter((g) => this.#ecg || !g.derivations.some((d) => d.ecg)).map(
      (g) => ({
        nom: g.nom,
        lignes: g.derivations.map((d) => ({ derivation: d, valeursUv: deriver(filtres, d) })),
      }),
    );
    const p: SignalPrepare = {
      groupes,
      fs: this.#meta.fs,
      iT0: this.#meta.i_t0,
      dureeStimS: this.#meta.duree_stim_s,
      nUtile: this.#meta.n_utile,
    };
    this.#cache.set(cle, p);
    return p;
  }

  /** Efface les signaux en clair gardés en mémoire (changement de segment, verrouillage). */
  effacer(): void {
    for (const x of this.#brut) x.fill(0);
    for (const p of this.#cache.values()) {
      for (const g of p.groupes) for (const l of g.lignes) l.valeursUv.fill(0);
    }
    this.#cache.clear();
  }
}
