// Orchestration de l'application : ouverture du paquet (et import d'une sauvegarde),
// calibration, lecture, cotation, fins de bloc et exports, pause. Chaque action est
// consignée dans le journal chaîné, écrit dans IndexedDB ; les réponses se
// reconstruisent à partir du journal. Le verrouillage, le profil et la démo
// arrivent à l'étape 4.
import { PanneauCotation } from "./cotation/panneau";
import { actionDeTouche, type EtatCotation, TYPES } from "./cotation/regles";
import { el } from "./dom";
import { ecranCalibration } from "./ecrans/calibration";
import { ecranAuRevoir, ecranFinBloc, type Progression } from "./ecrans/finbloc";
import { ErreurOuverture, ecranOuverture } from "./ecrans/ouverture";
import { sha256Paquet } from "./empreinte/sha256";
import { canonique } from "./journal/canonique";
import { type Entree, nouvelleSession, verifierChaine } from "./journal/chaine";
import { construireExport, estPrefixe, type Export, nomExport, telecharger, verifierExport } from "./journal/export";
import { Journal } from "./journal/journal";
import { rejouer } from "./journal/rejeu";
import { EcranLecture, type EvenementLecture, type Position } from "./lecture/ecran";
import { type ConfigLecture, lireConfigLecture, type Reglages, reglagesInitiaux } from "./lecture/reglages";
import { PreparateurSignal } from "./lecture/signal";
import type { LignePlan, Paquet } from "./relec/paquet";
import { type Calibration, calibrationValable } from "./signal/calibration";
import { ChronoActif } from "./session/chrono";
import { filtresEnregistres, type ReponseEnregistree, Session } from "./session/session";
import { demanderPersistance, nomBase, type Stockage, StockageIndexedDB } from "./stockage/stockage";
import { COMMIT_APP, VERSION_APP } from "./version";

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

function memesReponses(a: readonly ReponseEnregistree[], b: readonly ReponseEnregistree[]): boolean {
  const tri = (x: readonly ReponseEnregistree[]) => [...x].sort((p, q) => p.rang - q.rang);
  return canonique(tri(a)) === canonique(tri(b));
}

function mediane(v: readonly number[]): number | null {
  if (!v.length) return null;
  const t = [...v].sort((a, b) => a - b);
  const m = Math.floor(t.length / 2);
  return t.length % 2 ? (t[m] as number) : ((t[m - 1] as number) + (t[m] as number)) / 2;
}

/** Verrou du paquet pour cet onglet (Web Locks) : un seul onglet écrit dans la base. */
async function verrouiller(nom: string): Promise<(() => void) | null> {
  const locks = (navigator as Navigator & { locks?: LockManager }).locks;
  if (!locks) return () => {};
  return new Promise((resolve) => {
    void locks.request(nom, { ifAvailable: true }, (lock) => {
      if (!lock) {
        resolve(null);
        return undefined;
      }
      return new Promise<void>((liberer) => resolve(liberer));
    });
  });
}

async function lireSauvegarde(f: File): Promise<Export> {
  let x: unknown;
  try {
    x = JSON.parse(await f.text());
  } catch {
    throw new ErreurOuverture("Sauvegarde illisible : ce fichier n'est pas un export de l'application.");
  }
  const erreurs = verifierExport(x);
  if (erreurs.length) {
    throw new ErreurOuverture(`Sauvegarde refusée : elle est altérée (${erreurs[0]}). Prévenez Grégoire.`);
  }
  return x as Export;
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
  #tAffichageMs = 0;
  #avertissements: HTMLElement[] = [];
  #stockage: Stockage | null = null;
  #journal: Journal | null = null;
  #meta: Record<string, unknown> = {};
  #sha: Promise<string> | null = null;
  #libererVerrou: (() => void) | null = null;
  #validationEnCours = false;
  /** Numéro du dernier affichage demandé : un affichage dépassé est abandonné. */
  #jeton = 0;
  #largeur = { largeur: window.innerWidth, etroite: false };

  constructor(racine: HTMLElement) {
    this.#racine = racine;
    window.addEventListener("keydown", (e) => this.#touche(e), { capture: true });
    for (const t of ["keydown", "pointerdown", "pointermove", "wheel"] as const) {
      window.addEventListener(t, () => this.#chrono.activite(), { passive: true });
    }
  }

  demarrer(): void {
    this.#afficher(ecranOuverture((p, f, s) => this.#apresOuverture(p, f, s)));
  }

  /** Rappel de surveillerLargeur : consigné dès qu'un journal est ouvert. */
  largeurFenetre(largeur: number, etroite: boolean): void {
    this.#largeur = { largeur, etroite };
    this.#journal?.consigner("fenetre_etroite", { largeur_px: Math.round(largeur), etroite });
  }

  /** Rappel de surveillerZoom. */
  zoomModifie(dpr: number): void {
    this.#journal?.consigner("zoom_modifie", { device_pixel_ratio_milliemes: Math.round(dpr * 1000) });
  }

  #afficher(...noeuds: Node[]): void {
    this.#racine.replaceChildren(...this.#avertissements, ...noeuds);
  }

  #consigner(type: Parameters<Journal["consigner"]>[0], details: Record<string, unknown>): void {
    void this.#journal?.consigner(type, details).catch(() => {});
  }

  #erreurStockage(): void {
    this.#avertissements.push(
      el(
        "div",
        { class: "bandeau-avertissement", role: "alert" },
        "L'enregistrement dans ce navigateur a échoué. N'allez pas plus loin : exportez la " +
          "sauvegarde (bouton « Exporter ») et prévenez Grégoire.",
      ),
    );
    this.#racine.prepend(...this.#avertissements.slice(-1));
  }

  async #apresOuverture(p: Paquet, fichier: File, sauvegarde: File | null): Promise<void> {
    const nom = nomBase(p.index.lecteur, p.index.id_paquet);
    const config = lireConfigLecture(p.index.config_lecture);
    const liberer = await verrouiller(nom);
    if (!liberer) {
      throw new ErreurOuverture("Ce paquet est déjà ouvert dans un autre onglet : fermez-le d'abord.");
    }
    let stockage: Stockage;
    try {
      stockage = await StockageIndexedDB.ouvrir(nom);
    } catch {
      liberer();
      throw new ErreurOuverture(
        "Le stockage local de ce navigateur est indisponible (navigation privée ?) : " +
          "ouvrez l'application dans une fenêtre normale.",
      );
    }
    try {
      const sha = sha256Paquet(fichier);
      sha.catch(() => {});
      const local = await stockage.charger();
      if (verifierChaine(local.journal).length || !memesReponses(rejouer(local.journal), local.reponses)) {
        throw new ErreurOuverture(
          "La sauvegarde de ce navigateur est altérée : n'allez pas plus loin et prévenez Grégoire.",
        );
      }
      let entrees: Entree[] = local.journal;
      let importe: Export | null = null;
      if (sauvegarde) {
        importe = await lireSauvegarde(sauvegarde);
        if (importe.id_paquet !== p.index.id_paquet || importe.lecteur !== p.index.lecteur) {
          throw new ErreurOuverture("Sauvegarde refusée : elle ne correspond pas à ce paquet.");
        }
        if (importe.sha256_paquet !== (await sha)) {
          throw new ErreurOuverture("Sauvegarde refusée : le fichier du paquet n'est pas le même.");
        }
        if (!estPrefixe(local.journal, importe.journal)) {
          throw new ErreurOuverture(
            "Sauvegarde refusée : ce navigateur contient une lecture plus récente ou différente. " +
              "Prévenez Grégoire.",
          );
        }
        await stockage.ecrire({ entrees: importe.journal, reponses: importe.reponses, remplacer: true });
        for (const [cle, valeur] of [
          ["calibration", importe.calibration],
          ["profil", importe.profil],
        ] as const) {
          if (valeur && local.meta[cle] === undefined) {
            await stockage.ecrireMeta(cle, valeur);
            local.meta[cle] = valeur;
          }
        }
        entrees = importe.journal;
      }
      let session: Session;
      try {
        session = Session.depuisJournal(p.index, entrees);
      } catch {
        throw new ErreurOuverture("Le journal ne correspond pas au plan de ce paquet : prévenez Grégoire.");
      }
      this.#paquet = p;
      this.#config = config;
      this.#reglages = reglagesInitiaux(config);
      this.#session = session;
      this.#stockage = stockage;
      this.#meta = local.meta;
      this.#sha = sha;
      this.#libererVerrou = liberer;
      this.#calibration = (local.meta.calibration as Calibration | undefined) ?? null;
      const journal = new Journal(stockage, entrees, nouvelleSession());
      journal.surErreur = () => this.#erreurStockage();
      this.#journal = journal;
    } catch (e) {
      stockage.fermer();
      liberer();
      throw e;
    }
    this.#ouvrirJournal(p, fichier, sauvegarde);
  }

  #ouvrirJournal(p: Paquet, fichier: File, sauvegarde: File | null): void {
    const journal = this.#journal as Journal;
    this.#consigner("ouverture", {
      lecteur: p.index.lecteur,
      id_paquet: p.index.id_paquet,
      version_app: VERSION_APP,
      commit_app: COMMIT_APP,
      navigateur: navigator.userAgent,
    });
    if (sauvegarde) this.#consigner("import", { n_entrees: journal.entrees.length - 1 });
    void demanderPersistance().then((persistant) => this.#consigner("stockage", { persistant }));
    if (p.index.version_app_attendue !== VERSION_APP) {
      this.#consigner("version_differente", {
        version_app: VERSION_APP,
        version_app_attendue: p.index.version_app_attendue,
      });
      this.#avertissements.push(
        el(
          "div",
          { class: "bandeau-avertissement", role: "alert" },
          `Attention : ce paquet attend la version ${p.index.version_app_attendue} de ` +
            `l'application, et vous utilisez la version ${VERSION_APP}. Prévenez Grégoire.`,
        ),
      );
    }
    if (this.#largeur.etroite) this.largeurFenetre(this.#largeur.largeur, true);
    void (this.#sha as Promise<string>).then(
      (sha256_paquet) => this.#consigner("empreinte_paquet", { sha256_paquet, taille_octets: fichier.size }),
      () => this.#erreurStockage(),
    );
    this.#panneau = new PanneauCotation({
      surValider: (e) => void this.#valider(e),
      surRouvrir: () => this.#rouvrir(),
    });
    if (calibrationValable(this.#calibration, window.devicePixelRatio || 1)) {
      void this.#presenter();
      return;
    }
    this.#afficher(
      ecranCalibration(this.#calibration, (c) => {
        this.#calibration = c;
        this.#meta.calibration = c;
        void this.#stockage?.ecrireMeta("calibration", c).catch(() => this.#erreurStockage());
        this.#consigner("calibration", {
          largeur_carte_centiemes_px: Math.round(c.largeurCartePx * 100),
          device_pixel_ratio_milliemes: Math.round(c.devicePixelRatio * 1000),
        });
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

  #progression(): Progression {
    const s = this.#session as Session;
    const m = mediane(s.reponses.map((r) => r.duree_active_ms));
    return {
      blocsTermines: s.blocsTermines,
      nBlocs: s.nBlocs,
      restantes: s.nRestantes,
      estimationMs: m === null ? null : m * s.nRestantes,
    };
  }

  #liberer(): void {
    this.#ecran?.detruire();
    this.#ecran = null;
    this.#signal?.effacer();
    this.#signal = null;
  }

  #evenement(rang: number, e: EvenementLecture): void {
    switch (e.type) {
      case "longueur_page":
        this.#consigner("longueur_page", { rang, page_s: e.pageS });
        break;
      case "sensibilite":
      case "sensibilite_ecg":
        this.#consigner(e.type, { rang, uV_par_mm: e.uvParMm });
        break;
      case "filtres":
        this.#consigner("filtres", { rang, ...filtresEnregistres(e.filtres) });
        break;
      default:
        this.#consigner("navigation", { rang, action: e.type, debut_ms: Math.round(e.debutS * 1000) });
    }
  }

  /** Affiche la présentation courante du plan (ou la rouverte). */
  async #presenter(): Promise<void> {
    const s = this.#session as Session;
    const l = s.courante;
    const jeton = ++this.#jeton;
    this.#liberer();
    if (!l) {
      this.#auRevoir();
      return;
    }
    const segment = await (this.#paquet as Paquet).lireSegment(l.store_id);
    if (jeton !== this.#jeton) {
      segment.effacer();
      return;
    }
    this.#signal = new PreparateurSignal(segment);
    segment.effacer();
    const panneau = this.#panneau as PanneauCotation;
    const precedente = s.rouverte ? s.precedenteRouverte : null;
    panneau.charger(precedente ? etatDe(precedente) : undefined);
    panneau.rouvrirPossible = s.peutRouvrir;
    const exporter = el("button", { type: "button", class: "exporter", title: "Télécharger l'export" }, "Exporter");
    exporter.addEventListener("click", () => this.#exporter("demande", l.bloc));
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
      surEvenement: (e) => this.#evenement(l.rang, e),
      actionsEntete: [exporter],
    });
    this.#afficher(this.#ecran.racine);
    this.#ecran.dessiner();
    this.#tAffichageMs = Date.now();
    this.#consigner("affichage", { rang: l.rang, bloc: l.bloc, presentation_id: l.presentation_id });
    this.#chrono = new ChronoActif(INACTIVITE_MAX_S);
    this.#chrono.demarrer();
  }

  async #valider(e: EtatCotation): Promise<void> {
    const s = this.#session as Session;
    const l = s.courante;
    const r = this.#reglages as Reglages;
    const ecran = this.#ecran;
    if (!l || !ecran || e.reponse === null || this.#validationEnCours) return;
    this.#validationEnCours = true;
    try {
      const tValidationMs = Date.now();
      const dureeActiveMs = Math.round(this.#chrono.dureeS() * 1000);
      const sha256 = await (this.#sha as Promise<string>);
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
        t_affichage_ms: this.#tAffichageMs,
        t_validation_ms: tValidationMs,
        duree_active_ms: dureeActiveMs,
        n_pages_vues: ecran.nPagesVues,
        longueur_page_finale: r.pageS,
        sensibilite_finale: r.uvParMmEeg,
        filtres_finaux: filtresEnregistres(r.filtres),
        rouverte: s.rouverte,
        version_app: VERSION_APP,
        sha256_paquet: sha256,
      };
      const issue = s.enregistrer(rep);
      await (this.#journal as Journal).consigner("validation", { reponse: rep }, { reponse: rep });
      if (issue.finBloc) {
        this.#finBloc(l, issue.finPlan);
        return;
      }
      await this.#presenter();
    } catch {
      this.#erreurStockage();
    } finally {
      this.#validationEnCours = false;
    }
  }

  #finBloc(l: LignePlan, finPlan: boolean): void {
    const s = this.#session as Session;
    this.#liberer();
    this.#consigner("fin_bloc", { bloc: l.bloc, entrainement: l.entrainement, fin_plan: finPlan });
    this.#exporter("fin_bloc", l.bloc);
    this.#afficher(
      ecranFinBloc({
        entrainement: l.entrainement,
        bloc: l.bloc,
        nBlocs: s.nBlocs,
        finPlan,
        progression: this.#progression(),
        surContinuer: () => void this.#presenter(),
        surQuitter: () => this.#quitter(),
        surExporter: () => this.#exporter("demande", l.bloc),
      }),
    );
  }

  /** Consigne l'export puis télécharge le fichier (journal complet, entrée d'export comprise). */
  #exporter(motif: "fin_bloc" | "demande", bloc: number): void {
    const s = this.#session as Session;
    const journal = this.#journal as Journal;
    const fichier = nomExport(s.index.lecteur, s.index.phase, bloc, new Date());
    void (this.#sha as Promise<string>).then((sha256) => {
      this.#consigner("export", { fichier, motif });
      telecharger(
        fichier,
        construireExport({
          version_app: VERSION_APP,
          commit_app: COMMIT_APP,
          exporte_le: new Date().toISOString(),
          id_paquet: s.index.id_paquet,
          lecteur: s.index.lecteur,
          phase: s.index.phase,
          sha256_paquet: sha256,
          profil: this.#meta.profil ?? null,
          calibration: this.#meta.calibration ?? null,
          reponses: s.reponses,
          journal: [...journal.entrees],
        }),
      );
    });
  }

  #auRevoir(): void {
    const s = this.#session as Session;
    const dernier = s.plan.at(-1)?.bloc ?? 0;
    const bloc = s.courante?.bloc ?? dernier;
    this.#afficher(
      ecranAuRevoir({ progression: this.#progression(), surExporter: () => this.#exporter("demande", bloc) }),
    );
  }

  #quitter(): void {
    this.#liberer();
    this.#consigner("quitter", {});
    this.#auRevoir();
  }

  #rouvrir(): void {
    const s = this.#session as Session;
    if (this.#validationEnCours) return;
    const r = s.rouvrir();
    if (!r) return;
    void (this.#journal as Journal)
      .consigner("reouverture", { rang: r.rang }, { supprimer: r.rang })
      .catch(() => {});
    void this.#presenter();
  }

  #pause(v: boolean): void {
    const ecran = this.#ecran;
    const l = this.#session?.courante;
    if (!ecran || !l || ecran.enPause === v) return;
    ecran.enPause = v;
    this.#consigner(v ? "pause" : "reprise", { rang: l.rang });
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
