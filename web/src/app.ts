// Orchestration de l'application : ouverture du paquet, calibration, lecture,
// cotation, fins de bloc, pause. Le stockage durable, l'export et le journal
// arrivent à l'étape 3 ; le verrouillage, le profil et la démo à l'étape 4.
import { PanneauCotation } from "./cotation/panneau";
import { actionDeTouche, type EtatCotation, TYPES } from "./cotation/regles";
import { el } from "./dom";
import { ecranCalibration } from "./ecrans/calibration";
import { ecranAuRevoir, ecranFinBloc } from "./ecrans/finbloc";
import { ecranOuverture } from "./ecrans/ouverture";
import { EcranLecture, type Position } from "./lecture/ecran";
import { type ConfigLecture, lireConfigLecture, type Reglages, reglagesInitiaux } from "./lecture/reglages";
import { PreparateurSignal } from "./lecture/signal";
import type { LignePlan, Paquet } from "./relec/paquet";
import { type Calibration, calibrationValable } from "./signal/calibration";
import { ChronoActif } from "./session/chrono";
import { type ReponseEnregistree, Session } from "./session/session";
import { VERSION_APP } from "./version";

const INACTIVITE_MAX_S = 180;

function estChampTexte(cible: EventTarget | null): boolean {
  return (
    cible instanceof HTMLTextAreaElement ||
    (cible instanceof HTMLInputElement && ["text", "password", "search"].includes(cible.type))
  );
}

/** État de cotation correspondant à une réponse déjà enregistrée (réouverture). */
function etatDe(r: ReponseEnregistree): EtatCotation {
  const types = new Set(
    TYPES.filter(
      (t) =>
        ({
          acceleration: r.type_acceleration,
          ralentissement: r.type_ralentissement,
          sirpids: r.type_sirpids,
          autre: r.type_autre,
        })[t],
    ),
  );
  return { reponse: r.reponse, types, autreTexte: r.autre_texte, artefact: r.artefact };
}

export class Application {
  readonly #racine: HTMLElement;
  #calibration: Calibration | null = null;
  #paquet: Paquet | null = null;
  #session: Session | null = null;
  #config: ConfigLecture | null = null;
  #reglages: Reglages | null = null;
  #ecran: EcranLecture | null = null;
  #signal: PreparateurSignal | null = null;
  #panneau: PanneauCotation | null = null;
  #chrono = new ChronoActif(INACTIVITE_MAX_S);
  #tAffichage = "";
  #avertissement: HTMLElement | null = null;

  constructor(racine: HTMLElement) {
    this.#racine = racine;
    window.addEventListener("keydown", (e) => this.#touche(e), { capture: true });
    for (const t of ["keydown", "pointerdown", "pointermove", "wheel"] as const) {
      window.addEventListener(t, () => this.#chrono.activite(), { passive: true });
    }
  }

  demarrer(): void {
    this.#afficher(ecranOuverture((p) => this.#apresOuverture(p)));
  }

  #afficher(...noeuds: Node[]): void {
    this.#racine.replaceChildren(...noeuds);
  }

  #apresOuverture(p: Paquet): void {
    this.#paquet = p;
    this.#config = lireConfigLecture(p.index.config_lecture);
    this.#reglages = reglagesInitiaux(this.#config);
    this.#session = new Session(p.index);
    this.#panneau = new PanneauCotation({
      surValider: (e) => this.#valider(e),
      surRouvrir: () => this.#rouvrir(),
    });
    this.#avertissement =
      p.index.version_app_attendue !== VERSION_APP
        ? el(
            "div",
            { class: "bandeau-avertissement", role: "alert" },
            `Attention : ce paquet attend la version ${p.index.version_app_attendue} de ` +
              `l'application, et vous utilisez la version ${VERSION_APP}. Prévenez Grégoire.`,
          )
        : null;
    if (calibrationValable(this.#calibration, window.devicePixelRatio || 1)) {
      void this.#presenter();
      return;
    }
    this.#afficher(
      ecranCalibration(this.#calibration, (c) => {
        this.#calibration = c;
        void this.#presenter();
      }),
    );
  }

  #position(l: LignePlan): Position {
    const s = this.#session as Session;
    const bloc = s.memeBloc(l);
    return {
      phase: s.index.phase,
      bloc: l.bloc,
      nBlocs: s.nBlocs,
      rangDansBloc: bloc.indexOf(l) + 1,
      nDansBloc: bloc.length,
      entrainement: l.entrainement,
      rang: s.plan.indexOf(l) + 1,
      total: s.plan.length,
    };
  }

  #liberer(): void {
    this.#ecran?.detruire();
    this.#ecran = null;
    this.#signal?.effacer();
    this.#signal = null;
  }

  /** Affiche la présentation courante du plan (ou la rouverte). */
  async #presenter(): Promise<void> {
    const s = this.#session as Session;
    const l = s.courante;
    this.#liberer();
    if (!l) {
      this.#afficher(ecranAuRevoir());
      return;
    }
    const segment = await (this.#paquet as Paquet).lireSegment(l.store_id);
    this.#signal = new PreparateurSignal(segment);
    segment.effacer();
    const panneau = this.#panneau as PanneauCotation;
    const precedente = s.rouverte ? this.#reponseRouverte : null;
    panneau.charger(precedente ? etatDe(precedente) : undefined);
    panneau.rouvrirPossible = s.peutRouvrir;
    this.#ecran = new EcranLecture({
      config: this.#config as ConfigLecture,
      reglages: this.#reglages as Reglages,
      pxParMm: (this.#calibration as Calibration).pxParMm,
      position: this.#position(l),
      signal: this.#signal,
      ecgPresent: segment.meta.ecg_present,
      dureeStimS: segment.meta.duree_stim_s,
      panneau: panneau.racine,
      surReprendre: () => this.#pause(false),
    });
    this.#afficher(...(this.#avertissement ? [this.#avertissement] : []), this.#ecran.racine);
    this.#ecran.dessiner();
    this.#tAffichage = new Date().toISOString();
    this.#chrono = new ChronoActif(INACTIVITE_MAX_S);
    this.#chrono.demarrer();
  }

  #reponseRouverte: ReponseEnregistree | null = null;

  #valider(e: EtatCotation): void {
    const s = this.#session as Session;
    const l = s.courante;
    const r = this.#reglages as Reglages;
    if (!l || !this.#ecran || e.reponse === null) return;
    const rep: ReponseEnregistree = {
      lecteur: s.index.lecteur,
      phase: s.index.phase,
      bloc: l.bloc,
      rang: l.rang,
      presentation_id: l.presentation_id,
      store_id: l.store_id,
      entrainement: l.entrainement,
      reponse: e.reponse,
      type_acceleration: e.types.has("acceleration"),
      type_ralentissement: e.types.has("ralentissement"),
      type_sirpids: e.types.has("sirpids"),
      type_autre: e.types.has("autre"),
      autre_texte: e.types.has("autre") ? e.autreTexte.trim() : "",
      artefact: e.artefact,
      t_affichage: this.#tAffichage,
      t_validation: new Date().toISOString(),
      duree_active_s: Math.round(this.#chrono.dureeS() * 1000) / 1000,
      n_pages_vues: this.#ecran.nPagesVues,
      longueur_page_finale: r.pageS,
      sensibilite_finale: r.uvParMmEeg,
      filtres_finaux: { ...r.filtres },
      rouverte: s.rouverte,
      version_app: VERSION_APP,
      sha256_paquet: "",
    };
    const issue = s.enregistrer(rep);
    this.#reponseRouverte = null;
    if (issue.finBloc) {
      this.#liberer();
      this.#afficher(
        ecranFinBloc({
          entrainement: l.entrainement,
          bloc: l.bloc,
          nBlocs: s.nBlocs,
          finPlan: issue.finPlan,
          surContinuer: () => void this.#presenter(),
          surQuitter: () => {
            this.#liberer();
            this.#afficher(ecranAuRevoir());
          },
        }),
      );
      return;
    }
    void this.#presenter();
  }

  #rouvrir(): void {
    const s = this.#session as Session;
    const r = s.rouvrir();
    if (!r) return;
    this.#reponseRouverte = r;
    void this.#presenter();
  }

  #pause(v: boolean): void {
    if (!this.#ecran || this.#ecran.enPause === v) return;
    this.#ecran.enPause = v;
    if (v) this.#chrono.pause();
    else this.#chrono.demarrer();
  }

  #touche(e: KeyboardEvent): void {
    const ecran = this.#ecran;
    const panneau = this.#panneau;
    if (!ecran || !panneau || !this.#racine.contains(ecran.racine)) return;
    if (ecran.enPause) {
      if (e.key === "Escape") {
        e.preventDefault();
        this.#pause(false);
      } else if (e.key !== "Tab") {
        e.preventDefault();
      }
      return;
    }
    if (estChampTexte(e.target)) return; // le champ « Autre » gère Entrée et Échap lui-même
    if (ecran.touche(e)) {
      e.preventDefault();
      return;
    }
    const a = actionDeTouche(e);
    if (a) {
      e.preventDefault();
      if (a.type === "valider") panneau.valider();
      else if (a.type === "rouvrir") this.#rouvrir();
      else if (a.type === "pause") this.#pause(true);
      else panneau.appliquer(a);
      return;
    }
    if (e.key === " ") e.preventDefault();
  }
}
