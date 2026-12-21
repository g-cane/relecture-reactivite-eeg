// Orchestration de l'application : ouverture du paquet (ou de la démo) et import
// d'une sauvegarde ; première utilisation (profil, calibration, consignes) ; lecture,
// cotation, fins de bloc et exports ; pause ; verrouillage après inactivité.
// Chaque action est consignée dans le journal chaîné, écrit dans IndexedDB ; les
// réponses se reconstruisent à partir du journal.
import { EMPREINTE_CONSIGNES } from "./consignes/consignes";
import { PanneauCotation } from "./cotation/panneau";
import { actionDeTouche, type EtatCotation, TYPES } from "./cotation/regles";
import { el } from "./dom";
import { ecranCalibration } from "./ecrans/calibration";
import {
  type BandeauLargeur,
  bandeauLargeur,
  type EvenementBandeau,
  LARGEUR_TRACE_MIN_MM_DEFAUT,
  largeurTraceMm,
  type MesureTrace,
} from "./ecrans/largeur";
import { ecranConsignes } from "./ecrans/consignes";
import { ecranDemo } from "./ecrans/demo";
import { ecranAuRevoir, ecranFinBloc, type Progression } from "./ecrans/finbloc";
import { ErreurOuverture, ecranOuverture } from "./ecrans/ouverture";
import { ecranProfil } from "./ecrans/profil";
import { ecranVerrou } from "./ecrans/verrou";
import { sha256Paquet } from "./empreinte/sha256";
import { canonique } from "./journal/canonique";
import { type Entree, nouvelleSession, type TypeEntree, verifierChaine } from "./journal/chaine";
import { construireExport, estPrefixe, type Export, nomExport, telecharger, verifierExport } from "./journal/export";
import { Journal } from "./journal/journal";
import { rejouer } from "./journal/rejeu";
import { EcranLecture, type EvenementLecture, type Position } from "./lecture/ecran";
import { type ConfigLecture, lireConfigLecture, type Reglages, reglagesInitiaux } from "./lecture/reglages";
import { PreparateurSignal } from "./lecture/signal";
import { type Profil, profilValable } from "./profil/profil";
import { ErreurPaquet, type LignePlan, type Paquet } from "./relec/paquet";
import { type Calibration, calibrationValable } from "./signal/calibration";
import { ChronoActif } from "./session/chrono";
import { affichagesEnCours, filtresEnregistres, type ReponseEnregistree, Session } from "./session/session";
import {
  demanderPersistance,
  type MetaLecteur,
  MetaLecteurIndexedDB,
  nomBase,
  nomBaseLecteur,
  type Stockage,
  StockageIndexedDB,
} from "./stockage/stockage";
import { COMMIT_APP, VERSION_APP } from "./version";

const INACTIVITE_MAX_S = 180;
const VERROUILLAGE_MIN_DEFAUT = 15;
const VERIFICATION_INACTIVITE_MS = 5000;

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

function detailsCalibration(c: Calibration): Record<string, unknown> {
  return {
    largeur_carte_centiemes_px: Math.round(c.largeurCartePx * 100),
    device_pixel_ratio_milliemes: Math.round(c.devicePixelRatio * 1000),
  };
}

/** Ce qu'il faut pour reprendre une présentation après un verrouillage. */
/** Temps actif sauvegardé d'une présentation en cours (clé : n de son premier affichage). */
interface ChronoSauve {
  cle: number;
  duree_ms: number;
}

interface Reprise {
  debutS: number;
  pagesVues: string[];
  enPause: boolean;
}

interface DetailsMesure {
  largeur_trace_px: number | null;
  largeur_trace_dixiemes_mm: number | null;
  mm_par_s_milliemes: number | null;
}

/** Mesure du tracé pour le journal : entiers seulement (px, dixièmes de mm, millièmes de mm/s). */
function detailsMesure(m: MesureTrace | null): DetailsMesure {
  return m
    ? {
        largeur_trace_px: Math.round(m.largeurPx),
        largeur_trace_dixiemes_mm: Math.round(largeurTraceMm(m) * 10),
        mm_par_s_milliemes: Math.round(m.mmParS * 1000),
      }
    : { largeur_trace_px: null, largeur_trace_dixiemes_mm: null, mm_par_s_milliemes: null };
}

export class Application {
  readonly #racine: HTMLElement;
  #calibration: Calibration | null = null;
  #profil: Profil | null = null;
  #consignesLues = false;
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
  #metaLecteur: MetaLecteur | null = null;
  #journal: Journal | null = null;
  #meta: Record<string, unknown> = {};
  #sha: Promise<string> | null = null;
  #shaValeur: string | null = null;
  #libererVerrou: (() => void) | null = null;
  #validationEnCours = false;
  /** Numéro du dernier affichage demandé : un affichage dépassé est abandonné. */
  #jeton = 0;
  readonly #bandeauLargeur: BandeauLargeur;
  #derniereActivite = performance.now();
  #verrouillageMin = VERROUILLAGE_MIN_DEFAUT;
  #verrouille = false;
  #reprise: Reprise | null = null;
  #ecranAvantVerrou: Node[] = [];
  /** Dernier état connu du stockage persistant dans cette session (null : pas encore demandé). */
  #persistant: boolean | null = null;
  #bandeauStockage: HTMLElement | null = null;
  /** Présentation en cours : clé de son temps actif sauvegardé, et nombre de sessions. */
  #cleChrono: number | null = null;
  #nSessions = 1;

  constructor(racine: HTMLElement) {
    this.#racine = racine;
    this.#bandeauLargeur = bandeauLargeur((e, m) => this.#evenementBandeau(e, m));
    document.body.prepend(this.#bandeauLargeur.racine);
    window.addEventListener("keydown", (e) => this.#touche(e), { capture: true });
    for (const t of ["keydown", "pointerdown", "pointermove", "wheel"] as const) {
      window.addEventListener(
        t,
        () => {
          this.#derniereActivite = performance.now();
          this.#chrono.activite();
        },
        { passive: true },
      );
    }
    setInterval(() => {
      this.#verifierInactivite();
      this.#sauverChrono();
    }, VERIFICATION_INACTIVITE_MS);
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") this.#sauverChrono();
    });
    window.addEventListener("pagehide", () => this.#sauverChrono());
  }

  demarrer(): void {
    this.#afficher(
      ecranOuverture(
        (p, f, s) => this.#apresOuverture(p, f, s),
        () => this.#demo(),
      ),
    );
  }

  #demo(): void {
    this.#afficher(
      ecranDemo(
        (p, f) => this.#apresOuverture(p, f, null),
        () => this.demarrer(),
      ),
    );
  }

  /** Bandeau de largeur : apparition, disparition et fermeture, consignées. */
  #evenementBandeau(e: EvenementBandeau, m: MesureTrace | null): void {
    this.#consigner("bandeau_largeur", {
      evenement: e,
      largeur_fenetre_px: Math.round(window.innerWidth),
      page_s: m?.pageS ?? null,
      ...detailsMesure(m),
    });
  }

  /** Largeur du tracé (px et dixièmes de mm) et base de temps (millièmes de mm/s) : null hors de la lecture. */
  #mesureTrace(): DetailsMesure {
    const ecran = this.#ecran;
    return detailsMesure(ecran && this.#racine.contains(ecran.racine) ? ecran.mesureTrace : null);
  }

  /**
   * Rappel de surveillerZoom : la calibration ne vaut plus. En cours de lecture, elle est
   * redemandée tout de suite, puis la lecture reprend à la même page ; ailleurs, elle le
   * sera avant le prochain affichage d'un segment.
   */
  zoomModifie(dpr: number): void {
    this.#consigner("zoom_modifie", { device_pixel_ratio_milliemes: Math.round(dpr * 1000) });
    const ecran = this.#ecran;
    if (!this.#paquet || this.#verrouille || !ecran || !this.#racine.contains(ecran.racine)) return;
    if (this.#calibrationValable()) return;
    const reprise = { debutS: ecran.debutS, pagesVues: ecran.pagesVues, enPause: ecran.enPause };
    this.#chrono.pause();
    this.#sauverChrono();
    this.#jeton++;
    this.#liberer();
    this.#recalibrer(() => void this.#presenter(reprise));
  }

  /** Écran de calibration (zoom changé), puis `ensuite`. */
  #recalibrer(ensuite: () => void): void {
    this.#afficher(
      ecranCalibration(
        this.#calibration,
        (c) => {
          this.#enregistrerCalibration(c);
          ensuite();
        },
        "Le zoom du navigateur a changé : refaites la calibration avant de continuer la lecture.",
      ),
    );
  }

  #afficher(...noeuds: Node[]): void {
    this.#racine.replaceChildren(...this.#avertissements, ...noeuds);
    const ecran = this.#ecran;
    this.#bandeauLargeur.maj(ecran && noeuds.includes(ecran.racine) ? ecran.mesureTrace : null);
  }

  #consigner(type: TypeEntree, details: Record<string, unknown>): void {
    void this.#journal?.consigner(type, details).catch(() => {});
  }

  /**
   * Demande un stockage persistant. L'état est journalisé à la première réponse de la
   * session, puis seulement s'il change ; tant qu'il est refusé, un bandeau non bloquant
   * le signale. Redemandé à chaque fin de bloc.
   */
  #demanderPersistance(): void {
    void demanderPersistance().then((persistant) => {
      if (persistant !== this.#persistant) this.#consigner("stockage", { persistant });
      this.#persistant = persistant;
      if (!persistant && !this.#bandeauStockage) {
        this.#bandeauStockage = el(
          "div",
          { class: "bandeau-avertissement bandeau-stockage", role: "status" },
          "Votre navigateur peut effacer vos réponses : exportez à chaque fin de bloc. " +
            "Chrome ou Edge recommandés.",
        );
        this.#avertissements.push(this.#bandeauStockage);
        this.#racine.prepend(this.#bandeauStockage);
      } else if (persistant && this.#bandeauStockage) {
        this.#avertissements = this.#avertissements.filter((b) => b !== this.#bandeauStockage);
        this.#bandeauStockage.remove();
        this.#bandeauStockage = null;
      }
    });
  }

  /**
   * Sauvegarde, hors du journal, le temps actif de la présentation en cours : à la
   * reprise de la même présentation dans une autre session, il est repris et cumulé.
   */
  #sauverChrono(): void {
    if (this.#cleChrono === null || !this.#stockage) return;
    const valeur: ChronoSauve = { cle: this.#cleChrono, duree_ms: Math.round(this.#chrono.dureeS() * 1000) };
    const avant = this.#meta.chrono as ChronoSauve | undefined;
    if (avant?.cle === valeur.cle && avant.duree_ms === valeur.duree_ms) return;
    this.#meta.chrono = valeur;
    void this.#stockage.ecrireMeta("chrono", valeur).catch(() => {});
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

  async #apresOuverture(p: Paquet, fichier: Blob, sauvegarde: File | null): Promise<void> {
    const lecteur = p.index.lecteur;
    const nom = nomBase(lecteur, p.index.id_paquet);
    const config = lireConfigLecture(p.index.config_lecture);
    const liberer = await verrouiller(nom);
    if (!liberer) {
      throw new ErreurOuverture("Ce paquet est déjà ouvert dans un autre onglet : fermez-le d'abord.");
    }
    let stockage: Stockage;
    let metaLecteur: MetaLecteur;
    try {
      stockage = await StockageIndexedDB.ouvrir(nom);
      metaLecteur = await MetaLecteurIndexedDB.ouvrir(nomBaseLecteur(lecteur));
    } catch {
      liberer();
      throw new ErreurOuverture(
        "Le stockage local de ce navigateur est indisponible (navigation privée ?) : " +
          "ouvrez l'application dans une fenêtre normale.",
      );
    }
    try {
      const sha = sha256Paquet(fichier);
      sha.then((h) => (this.#shaValeur = h)).catch(() => {});
      const local = await stockage.charger();
      const duLecteur = await metaLecteur.lire();
      if (verifierChaine(local.journal).length || !memesReponses(rejouer(local.journal), local.reponses)) {
        throw new ErreurOuverture(
          "La sauvegarde de ce navigateur est altérée : n'allez pas plus loin et prévenez Grégoire.",
        );
      }
      let entrees: Entree[] = local.journal;
      if (sauvegarde) {
        const importe = await lireSauvegarde(sauvegarde);
        if (importe.id_paquet !== p.index.id_paquet || importe.lecteur !== lecteur) {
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
        // Le profil suit la sauvegarde ; la calibration non : elle dépend de l'écran.
        if (importe.profil && local.meta.profil === undefined) {
          await stockage.ecrireMeta("profil", importe.profil);
          local.meta.profil = importe.profil;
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
      this.#metaLecteur = metaLecteur;
      this.#meta = local.meta;
      this.#sha = sha;
      this.#libererVerrou = liberer;
      const min = p.index.config_lecture.verrouillage_inactivite_min;
      this.#verrouillageMin = typeof min === "number" && min > 0 ? min : VERROUILLAGE_MIN_DEFAUT;
      // Profil et calibration : ceux du paquet, sinon ceux du lecteur dans ce navigateur.
      const profil = local.meta.profil ?? duLecteur.profil;
      this.#profil = profilValable(profil, lecteur) ? profil : null;
      // Calibration : la plus récente faite dans ce navigateur.
      this.#calibration = ((duLecteur.calibration ?? local.meta.calibration) as Calibration | undefined) ?? null;
      this.#consignesLues =
        duLecteur.consignes === EMPREINTE_CONSIGNES ||
        entrees.some((e) => e.type === "consignes" && e.details.empreinte_consignes === EMPREINTE_CONSIGNES);
      const journal = new Journal(stockage, entrees, nouvelleSession());
      journal.surErreur = () => this.#erreurStockage();
      this.#journal = journal;
    } catch (e) {
      stockage.fermer();
      metaLecteur.fermer();
      liberer();
      throw e;
    }
    this.#ouvrirJournal(p, fichier, sauvegarde);
  }

  #ouvrirJournal(p: Paquet, fichier: Blob, sauvegarde: File | null): void {
    const journal = this.#journal as Journal;
    this.#consigner("ouverture", {
      lecteur: p.index.lecteur,
      id_paquet: p.index.id_paquet,
      version_app: VERSION_APP,
      commit_app: COMMIT_APP,
      navigateur: navigator.userAgent,
    });
    if (sauvegarde) this.#consigner("import", { n_entrees: journal.entrees.length - 1 });
    this.#demanderPersistance();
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
    this.#bandeauLargeur.fixerSeuil(this.#config?.largeur_trace_min_mm ?? LARGEUR_TRACE_MIN_MM_DEFAUT);
    this.#bandeauLargeur.reinitialiser();
    void (this.#sha as Promise<string>).then(
      (sha256_paquet) => this.#consigner("empreinte_paquet", { sha256_paquet, taille_octets: fichier.size }),
      () => this.#erreurStockage(),
    );
    this.#panneau = new PanneauCotation({
      surValider: (e) => this.#valider(e),
      surRouvrir: () => this.#rouvrir(),
    });
    // Profil et calibration repris du lecteur : copiés dans ce paquet, et consignés.
    if (this.#profil && this.#meta.profil === undefined) this.#enregistrerProfil(this.#profil);
    if (
      this.#calibration &&
      this.#calibrationValable() &&
      JSON.stringify(this.#meta.calibration) !== JSON.stringify(this.#calibration)
    ) {
      this.#enregistrerCalibration(this.#calibration);
    }
    this.#suite();
  }

  #calibrationValable(): boolean {
    return calibrationValable(this.#calibration, window.devicePixelRatio || 1);
  }

  #enregistrerMeta(cle: string, valeur: unknown): void {
    this.#meta[cle] = valeur;
    void this.#stockage?.ecrireMeta(cle, valeur).catch(() => this.#erreurStockage());
    void this.#metaLecteur?.ecrire(cle, valeur).catch(() => this.#erreurStockage());
  }

  #enregistrerProfil(p: Profil): void {
    this.#profil = p;
    this.#enregistrerMeta("profil", p);
    this.#consigner("profil", { ...p });
  }

  #enregistrerCalibration(c: Calibration): void {
    this.#calibration = c;
    this.#enregistrerMeta("calibration", c);
    this.#consigner("calibration", detailsCalibration(c));
  }

  /** Première utilisation (profil, calibration, consignes), puis la lecture. */
  #suite(): void {
    const code = (this.#paquet as Paquet).index.lecteur;
    if (!this.#profil) {
      this.#afficher(
        ecranProfil(code, (p) => {
          this.#enregistrerProfil(p);
          this.#suite();
        }),
      );
      return;
    }
    if (!this.#calibrationValable()) {
      this.#afficher(
        ecranCalibration(this.#calibration, (c) => {
          this.#enregistrerCalibration(c);
          this.#suite();
        }),
      );
      return;
    }
    if (!this.#consignesLues) {
      this.#afficher(
        ecranConsignes(() => {
          this.#consignesLues = true;
          void this.#metaLecteur?.ecrire("consignes", EMPREINTE_CONSIGNES).catch(() => this.#erreurStockage());
          this.#consigner("consignes", { empreinte_consignes: EMPREINTE_CONSIGNES });
          this.#suite();
        }),
      );
      return;
    }
    void this.#presenter();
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
        this.#consigner("longueur_page", {
          rang,
          page_s: e.pageS,
          debut_ms: Math.round(e.debutS * 1000),
          ...this.#mesureTrace(),
        });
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

  /**
   * Affiche la présentation courante du plan (ou la rouverte). Avec `reprise`
   * (après un verrouillage) : même page, même temps actif, pas de nouvel affichage.
   */
  async #presenter(reprise: Reprise | null = null): Promise<void> {
    const s = this.#session as Session;
    const l = s.courante;
    const jeton = ++this.#jeton;
    this.#liberer();
    if (!l) {
      this.#auRevoir();
      return;
    }
    // Zoom changé depuis la calibration : aucune lecture avant de l'avoir refaite.
    if (!this.#calibrationValable()) {
      this.#recalibrer(() => void this.#presenter(reprise));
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
    if (!reprise) {
      const precedente = s.rouverte ? s.precedenteRouverte : null;
      panneau.charger(precedente ? etatDe(precedente) : undefined);
    }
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
      panneau: panneau.racine,
      surReprendre: () => this.#pause(false),
      surEvenement: (e) => this.#evenement(l.rang, e),
      surMesureTrace: (m) => this.#bandeauLargeur.maj(m),
      actionsEntete: [exporter],
      ...(reprise ? { reprise } : {}),
    });
    this.#afficher(this.#ecran.racine);
    this.#ecran.dessiner();
    if (reprise) {
      if (reprise.enPause) this.#ecran.enPause = true;
      else this.#chrono.demarrer();
      return;
    }
    this.#tAffichageMs = Date.now();
    // Temps actif et sessions des affichages précédents de cette présentation (depuis sa
    // dernière validation ou réouverture), par exemple avant une fermeture du navigateur.
    this.#sauverChrono();
    const journal = this.#journal as Journal;
    const precedents = affichagesEnCours(journal.entrees, l.rang);
    const cle = precedents[0]?.n ?? journal.entrees.length;
    this.#nSessions = new Set([...precedents.map((x) => x.session), journal.session]).size;
    this.#consigner("affichage", {
      rang: l.rang,
      bloc: l.bloc,
      presentation_id: l.presentation_id,
      debut_ms: Math.round(this.#ecran.debutS * 1000),
      page_s: (this.#reglages as Reglages).pageS,
      ...this.#mesureTrace(),
    });
    this.#chrono = new ChronoActif(INACTIVITE_MAX_S);
    const sauve = this.#meta.chrono as ChronoSauve | undefined;
    if (precedents.length > 0 && sauve?.cle === cle) this.#chrono.ajouter(sauve.duree_ms);
    this.#cleChrono = cle;
    this.#chrono.demarrer();
  }

  /**
   * Valide la cotation. Tout se fait dans le geste du lecteur (touche Entrée ou clic),
   * sans attente : la réponse et son entrée de journal sont scellées, et l'export de
   * fin de bloc part tout de suite (§ 6.5). L'écriture dans IndexedDB suit.
   */
  #valider(e: EtatCotation): void {
    const s = this.#session as Session;
    const l = s.courante;
    const r = this.#reglages as Reglages;
    const ecran = this.#ecran;
    const panneau = this.#panneau as PanneauCotation;
    if (!l || !ecran || e.reponse === null || this.#validationEnCours) return;
    if (this.#shaValeur === null) {
      // L'empreinte du paquet entre dans la réponse. La dernière validation d'un bloc doit
      // exporter dans le geste du lecteur : elle attend d'être refaite ; les autres attendent.
      const finira = s.memeBloc(l).every((x) => x.rang === l.rang || s.reponseDe(x.rang) !== undefined);
      if (finira) {
        panneau.signaler("Calcul de l'empreinte du paquet en cours : validez à nouveau dans un instant.");
        return;
      }
      this.#validationEnCours = true;
      void (this.#sha as Promise<string>)
        .finally(() => (this.#validationEnCours = false))
        .then(
          () => this.#valider(e),
          () => this.#erreurStockage(),
        );
      return;
    }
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
      t_validation_ms: Date.now(),
      duree_active_ms: Math.round(this.#chrono.dureeS() * 1000),
      n_sessions: this.#nSessions,
      n_pages_vues: ecran.nPagesVues,
      longueur_page_finale: r.pageS,
      mm_par_s_final_milliemes: this.#mesureTrace().mm_par_s_milliemes,
      sensibilite_finale: r.uvParMmEeg,
      filtres_finaux: filtresEnregistres(r.filtres),
      rouverte: s.rouverte,
      version_app: VERSION_APP,
      sha256_paquet: this.#shaValeur,
    };
    this.#cleChrono = null;
    const issue = s.enregistrer(rep);
    const ecriture = (this.#journal as Journal).consigner("validation", { reponse: rep }, { reponse: rep });
    let fichier: string | null = null;
    if (issue.finBloc) {
      this.#consigner("fin_bloc", { bloc: l.bloc, entrainement: l.entrainement, fin_plan: issue.finPlan });
      this.#demanderPersistance();
      fichier = this.#exporter("fin_bloc", l.bloc);
    }
    this.#validationEnCours = true;
    ecriture
      .then(
        () => (issue.finBloc ? this.#finBloc(l, issue.finPlan, fichier) : this.#presenter()),
        () => this.#erreurStockage(),
      )
      .finally(() => (this.#validationEnCours = false));
  }

  #finBloc(l: LignePlan, finPlan: boolean, fichier: string | null): void {
    const s = this.#session as Session;
    this.#jeton++;
    this.#liberer();
    this.#afficher(
      ecranFinBloc({
        entrainement: l.entrainement,
        bloc: l.bloc,
        nBlocs: s.nBlocs,
        finPlan,
        progression: this.#progression(),
        nomExport: fichier,
        surContinuer: () => void this.#presenter(),
        surQuitter: () => this.#quitter(),
        surExporter: () => this.#exporter("demande", l.bloc),
      }),
    );
  }

  /**
   * Consigne l'export puis télécharge le fichier (journal complet, entrée d'export
   * comprise), sans attente : à appeler dans un geste du lecteur. Renvoie le nom du
   * fichier, ou null si l'empreinte du paquet n'est pas encore connue.
   */
  #exporter(motif: "fin_bloc" | "demande", bloc: number): string | null {
    const s = this.#session as Session;
    const journal = this.#journal as Journal;
    if (this.#shaValeur === null) return null;
    const fichier = nomExport(s.index.lecteur, s.index.phase, bloc, new Date());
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
        sha256_paquet: this.#shaValeur,
        profil: this.#meta.profil ?? null,
        calibration: this.#meta.calibration ?? null,
        reponses: s.reponses,
        journal: [...journal.entrees],
      }),
    );
    return fichier;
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
    this.#chrono.pause();
    this.#sauverChrono();
    this.#cleChrono = null;
    this.#jeton++;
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

  #verifierInactivite(): void {
    if (!this.#paquet || this.#verrouille) return;
    if (performance.now() - this.#derniereActivite >= this.#verrouillageMin * 60_000) this.#verrouiller();
  }

  /** Verrouillage (§ 6.5) : signal et clé effacés de la mémoire, mot de passe redemandé. */
  #verrouiller(): void {
    const paquet = this.#paquet as Paquet;
    const ecran = this.#ecran;
    this.#verrouille = true;
    this.#reprise = ecran ? { debutS: ecran.debutS, pagesVues: ecran.pagesVues, enPause: ecran.enPause } : null;
    this.#ecranAvantVerrou = this.#reprise
      ? []
      : [...this.#racine.childNodes].filter((n) => !this.#avertissements.includes(n as HTMLElement));
    this.#chrono.pause();
    this.#sauverChrono();
    this.#jeton++;
    this.#liberer();
    paquet.verrouiller();
    this.#consigner("verrouillage", { inactivite_min: this.#verrouillageMin });
    this.#afficher(ecranVerrou(this.#verrouillageMin, (mdp) => this.#deverrouiller(mdp)));
  }

  /** Redérive la clé et revérifie l'index ; renvoie un message d'erreur, ou null. */
  async #deverrouiller(mdp: string): Promise<string | null> {
    const paquet = this.#paquet as Paquet;
    try {
      await paquet.deverrouiller(mdp);
    } catch (e) {
      this.#consigner("deverrouillage_refuse", {});
      return e instanceof ErreurPaquet ? e.message : "Déverrouillage impossible.";
    }
    this.#verrouille = false;
    this.#derniereActivite = performance.now();
    this.#consigner("deverrouillage", {});
    const reprise = this.#reprise;
    this.#reprise = null;
    if (reprise && this.#session?.courante) void this.#presenter(reprise);
    else this.#afficher(...this.#ecranAvantVerrou);
    return null;
  }

  #touche(e: KeyboardEvent): void {
    const ecran = this.#ecran;
    const panneau = this.#panneau;
    if (!ecran || !panneau || this.#verrouille || !this.#racine.contains(ecran.racine)) return;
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
