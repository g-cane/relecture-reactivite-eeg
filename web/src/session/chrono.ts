// Temps actif de lecture (§ 6.7) : on additionne les intervalles entre deux
// actions du lecteur ; un intervalle de plus de `inactiviteMaxS` (3 min) n'est pas
// compté, ni le temps passé en pause.

export class ChronoActif {
  readonly #maxMs: number;
  readonly #maintenant: () => number;
  #totalMs = 0;
  #derniere: number | null = null;

  constructor(inactiviteMaxS: number, maintenant: () => number = () => performance.now()) {
    this.#maxMs = inactiviteMaxS * 1000;
    this.#maintenant = maintenant;
  }

  #cumuler(t: number): void {
    if (this.#derniere !== null) {
      const ecart = t - this.#derniere;
      if (ecart > 0 && ecart <= this.#maxMs) this.#totalMs += ecart;
    }
  }

  /** Ajoute un temps actif déjà compté, en ms (sessions précédentes de la même présentation). */
  ajouter(ms: number): void {
    if (Number.isFinite(ms) && ms > 0) this.#totalMs += ms;
  }

  /** Démarre (ou reprend après une pause) : l'instant présent compte comme une action. */
  demarrer(): void {
    this.#derniere = this.#maintenant();
  }

  /** Une action du lecteur (touche, clic, mouvement de souris). */
  activite(): void {
    if (this.#derniere === null) return;
    const t = this.#maintenant();
    this.#cumuler(t);
    this.#derniere = t;
  }

  /** Pause : le temps écoulé depuis la dernière action est compté s'il est court, puis plus rien. */
  pause(): void {
    if (this.#derniere === null) return;
    this.#cumuler(this.#maintenant());
    this.#derniere = null;
  }

  get enPause(): boolean {
    return this.#derniere === null;
  }

  /** Temps actif en secondes, jusqu'à maintenant. */
  dureeS(): number {
    let total = this.#totalMs;
    if (this.#derniere !== null) {
      const ecart = this.#maintenant() - this.#derniere;
      if (ecart > 0 && ecart <= this.#maxMs) total += ecart;
    }
    return total / 1000;
  }
}
