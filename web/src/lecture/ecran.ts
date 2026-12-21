// Écran de lecture (§ 6.3) : en-tête, barre d'outils, tracé et panneau de cotation.
// Le DOM ne contient rien qui identifie le segment : seulement la position dans le
// plan, et le tracé, dessiné dans un canvas.
import { el, nombreFr } from "../dom";
import type { MesureTrace } from "../ecrans/largeur";
import {
  COUPE_BANDE_HZ,
  decrireFiltres,
  PASSE_BAS_HZ,
  PASSE_HAUT_HZ,
  type ReglageFiltres,
} from "../signal/filtres";
import {
  borner,
  bornesPage,
  pageContenant,
  debutCentre,
  mmParSeconde,
  pageSuivante,
  palierVoisin,
  type Bornes,
} from "./geometrie";
import type { ConfigLecture, Reglages } from "./reglages";
import type { PreparateurSignal } from "./signal";
import { Frise } from "./frise";
import { dessiner, MARGES } from "./trace";

/** Action journalisée. */
export type EvenementLecture =
  | {
      type: "page_suivante" | "page_precedente" | "demi_page" | "recentrer" | "frise";
      debutS: number;
    }
  | { type: "longueur_page"; pageS: number; debutS: number }
  | { type: "sensibilite"; uvParMm: number }
  | { type: "sensibilite_ecg"; uvParMm: number }
  | { type: "filtres"; filtres: ReglageFiltres };

export interface Position {
  phase: number;
  bloc: number;
  nBlocs: number;
  rangDansBloc: number;
  nDansBloc: number;
  entrainement: boolean;
  /** Rang dans le plan (à partir de 1) et taille du plan. */
  rang: number;
  total: number;
}

export interface OptionsEcran {
  config: ConfigLecture;
  reglages: Reglages;
  pxParMm: number;
  position: Position;
  signal: PreparateurSignal;
  ecgPresent: boolean;
  panneau: HTMLElement;
  surEvenement?: (e: EvenementLecture) => void;
  surReprendre?: () => void;
  /** Boutons ajoutés à droite de l'en-tête (export à la demande). */
  actionsEntete?: HTMLElement[];
  /** Mesure du tracé (largeur, calibration, page, base de temps), à chaque mise à jour des textes. */
  surMesureTrace?: (m: MesureTrace) => void;
  /** Reprise après un verrouillage : même page, mêmes pages déjà vues. */
  reprise?: { debutS: number; pagesVues: readonly string[] };
}

function texteEntete(p: Position): string {
  const seg = `segment ${p.rangDansBloc}/${p.nDansBloc}`;
  if (p.entrainement) return `Phase ${p.phase} — entraînement — ${seg}`;
  return `Phase ${p.phase} — bloc ${p.bloc}/${p.nBlocs} — ${seg}`;
}

function options(valeurs: readonly number[], actuelle: number, suffixe: string): HTMLOptionElement[] {
  return valeurs.map((v) => {
    const o = el("option", { value: String(v) }, `${nombreFr(v)}${suffixe}`);
    o.selected = v === actuelle;
    return o;
  });
}

export class EcranLecture {
  readonly racine: HTMLElement;
  readonly #o: OptionsEcran;
  readonly #canvas: HTMLCanvasElement;
  readonly #zone: HTMLElement;
  readonly #baseTemps: HTMLElement;
  readonly #boutonFiltres: HTMLButtonElement;
  readonly #boutonPage: HTMLButtonElement;
  readonly #selSens: HTMLSelectElement;
  readonly #selEcg: HTMLSelectElement | null;
  readonly #menuFiltres: HTMLElement;
  readonly #observateur: ResizeObserver;
  readonly #frise: Frise;
  readonly #voile: HTMLElement;
  readonly #aside: HTMLElement;
  #debutS: number;
  #pagesVues = new Set<string>();
  #image = 0;

  constructor(o: OptionsEcran) {
    this.#o = o;
    const r = o.reglages;
    const paliers = o.config.sensibilite_uV_par_mm.paliers;

    const p = o.position;
    const entete = el(
      "header",
      { class: "entete" },
      el("span", { class: "position" }, texteEntete(p)),
      p.entrainement ? el("span", { class: "badge-entrainement" }, "Entraînement") : null,
      el(
        "div",
        { class: "progression" },
        el("progress", { max: p.total, value: p.rang - 1, "aria-label": "Progression" }),
        el("span", { class: "compteur" }, `${p.rang} / ${p.total}`),
      ),
      ...(o.actionsEntete ?? []),
    );

    this.#boutonPage = el("button", { type: "button", class: "bouton-page", title: "Touche P : 10, 20, 30 s" });
    this.#boutonPage.addEventListener("click", () => this.basculerPage());

    this.#selSens = el("select", { "aria-label": "Sensibilité EEG" }, ...options(paliers, r.uvParMmEeg, " µV/mm"));
    this.#selSens.addEventListener("change", () => this.#changerSens(Number(this.#selSens.value)));
    const moins = el(
      "button",
      { type: "button", title: "Réduire les tracés (touche ↓)", "aria-label": "Réduire les tracés" },
      "−",
    );
    const plus = el(
      "button",
      { type: "button", title: "Agrandir les tracés (touche ↑)", "aria-label": "Agrandir les tracés" },
      "+",
    );
    moins.addEventListener("click", () => this.sensibilite(-1));
    plus.addEventListener("click", () => this.sensibilite(1));

    this.#selEcg = o.ecgPresent
      ? el("select", { "aria-label": "Sensibilité ECG" }, ...options(paliers, r.uvParMmEcg, " µV/mm"))
      : null;
    this.#selEcg?.addEventListener("change", () => {
      r.uvParMmEcg = Number(this.#selEcg?.value);
      this.#selEcg?.blur();
      o.surEvenement?.({ type: "sensibilite_ecg", uvParMm: r.uvParMmEcg });
      this.dessiner();
    });

    this.#menuFiltres = this.#construireMenuFiltres();
    this.#boutonFiltres = el("button", {
      type: "button",
      class: "bouton-filtres",
      title: "Touche F",
      "aria-expanded": "false",
      "aria-haspopup": "true",
    });
    this.#boutonFiltres.addEventListener("click", () => {
      this.basculerFiltres();
      this.#boutonFiltres.blur();
    });

    const prec = el("button", { type: "button", title: "Touche ←" }, "◀ Page précédente");
    const suiv = el("button", { type: "button", title: "Touche →" }, "Page suivante ▶");
    const centre = el("button", { type: "button", title: "Touche Origine" }, "Recentrer");
    prec.addEventListener("click", () => this.deplacer(-1, false));
    suiv.addEventListener("click", () => this.deplacer(1, false));
    centre.addEventListener("click", () => this.recentrer());
    this.#baseTemps = el("span", { class: "base-temps" });

    const outils = el(
      "div",
      { class: "barre-outils" },
      el("div", { class: "groupe" }, prec, centre, suiv),
      el("div", { class: "groupe" }, el("span", {}, "Page :"), this.#boutonPage),
      el(
        "div",
        { class: "groupe" },
        el("label", {}, "Sensibilité : ", this.#selSens),
        moins,
        plus,
      ),
      el("div", { class: "groupe filtres" }, this.#boutonFiltres, this.#menuFiltres),
      this.#selEcg ? el("div", { class: "groupe" }, el("label", {}, "ECG : ", this.#selEcg)) : null,
      el("div", { class: "groupe" }, this.#baseTemps),
    );

    this.#frise = new Frise((t) => this.allerA(t));
    this.#canvas = el("canvas", { "aria-label": "Tracé EEG" });
    const reprendre = el("button", { type: "button", class: "valider" }, "Reprendre ", el("kbd", {}, "Échap"));
    reprendre.addEventListener("click", () => o.surReprendre?.());
    this.#voile = el(
      "div",
      { class: "voile-pause", hidden: true },
      el("p", {}, "Lecture en pause : le tracé est masqué et le temps n'est pas compté."),
      reprendre,
    );
    this.#zone = el("div", { class: "zone-trace" }, this.#canvas, this.#voile);
    this.racine = el(
      "div",
      { class: "ecran-lecture" },
      entete,
      outils,
      el("div", { class: "zone-frise" }, this.#frise.racine),
      this.#zone,
      (this.#aside = el("aside", { class: "panneau-cotation" }, o.panneau)),
    );
    this.#debutS = o.reprise ? borner(o.reprise.debutS, this.#bornes()) : debutCentre(r.pageS, this.#bornes());
    for (const v of o.reprise?.pagesVues ?? []) this.#pagesVues.add(v);
    // Redessin au plus une fois par image (le texte de la barre d'outils peut changer sa hauteur).
    this.#observateur = new ResizeObserver(() => {
      if (this.#image !== 0) return;
      this.#image = requestAnimationFrame(() => {
        this.#image = 0;
        this.dessiner();
      });
    });
    this.#observateur.observe(this.#zone);
    this.#majTextes();
  }

  /** Pause : tracé masqué, panneau et outils inactifs ; la page et les réglages restent. */
  set enPause(v: boolean) {
    this.#voile.hidden = !v;
    this.#canvas.style.visibility = v ? "hidden" : "";
    this.#frise.racine.style.visibility = v ? "hidden" : "";
    this.#aside.inert = v;
    for (const e of this.racine.querySelectorAll<HTMLElement>(".barre-outils")) e.inert = v;
    if (v) this.#voile.querySelector("button")?.focus();
  }

  get enPause(): boolean {
    return !this.#voile.hidden;
  }

  get debutS(): number {
    return this.#debutS;
  }

  get nPagesVues(): number {
    return this.#pagesVues.size;
  }

  get pagesVues(): string[] {
    return [...this.#pagesVues];
  }

  #bornes(): Bornes {
    const [avant, apres] = this.#o.config.fenetre_affichee_s;
    return bornesPage(-avant, apres, this.#o.reglages.pageS);
  }

  #construireMenuFiltres(): HTMLElement {
    const f = this.#o.reglages.filtres;
    const ph = el("select", { "aria-label": "Passe-haut" }, ...options(PASSE_HAUT_HZ, f.passeHautHz, " Hz"));
    const pb = el("select", { "aria-label": "Passe-bas" }, ...options(PASSE_BAS_HZ, f.passeBasHz, " Hz"));
    const cb = el("input", { type: "checkbox" });
    cb.checked = f.coupeBande;
    const appliquer = (e: Event) => {
      (e.target as HTMLElement).blur();
      this.#o.reglages.filtres = {
        passeHautHz: Number(ph.value),
        passeBasHz: Number(pb.value),
        coupeBande: cb.checked,
      };
      this.#o.surEvenement?.({ type: "filtres", filtres: this.#o.reglages.filtres });
      this.#majTextes();
      this.dessiner();
    };
    for (const c of [ph, pb, cb]) c.addEventListener("change", appliquer);
    return el(
      "div",
      { class: "menu-filtres", hidden: true },
      el("label", {}, "Passe-haut : ", ph),
      el("label", {}, "Passe-bas : ", pb),
      el("label", {}, cb, ` Coupe-bande ${COUPE_BANDE_HZ} Hz`),
    );
  }

  #majTextes(): void {
    const r = this.#o.reglages;
    this.#boutonPage.textContent = `${r.pageS} s`;
    this.#boutonPage.setAttribute("aria-label", `Page de ${r.pageS} s ; changer`);
    this.#selSens.value = String(r.uvParMmEeg);
    this.#boutonFiltres.textContent = `Filtres : ${decrireFiltres(r.filtres)} ▾`;
    const d = this.#o.config.filtres;
    const modifies =
      r.filtres.passeHautHz !== d.passe_haut_Hz ||
      r.filtres.passeBasHz !== d.passe_bas_Hz ||
      r.filtres.coupeBande !== Boolean(d.coupe_bande_Hz);
    this.#boutonFiltres.classList.toggle("modifie", modifies);
    this.#boutonFiltres.setAttribute(
      "aria-label",
      `Filtres : ${decrireFiltres(r.filtres)}${modifies ? ", différents des réglages par défaut" : ""} ; ouvrir le menu`,
    );
    const t = this.mesureTrace;
    if (t) {
      this.#baseTemps.textContent = `Base de temps : ${nombreFr(t.mmParS, 1)} mm/s`;
      this.#o.surMesureTrace?.(t);
    }
  }

  /** Largeur du tracé (px CSS), calibration, page et base de temps (mm/s), ou null hors de l'écran. */
  get mesureTrace(): MesureTrace | null {
    const largeur = this.#zone.clientWidth;
    if (largeur <= 0) return null;
    const largeurPx = Math.max(0, largeur - MARGES.gauche - MARGES.droite);
    const { pxParMm } = this.#o;
    const pageS = this.#o.reglages.pageS;
    return { largeurPx, pxParMm, pageS, mmParS: mmParSeconde(largeurPx, pxParMm, pageS) };
  }

  #changerSens(v: number): void {
    this.#o.reglages.uvParMmEeg = v;
    this.#selSens.blur();
    this.#o.surEvenement?.({ type: "sensibilite", uvParMm: v });
    this.#majTextes();
    this.dessiner();
  }

  /** +1 agrandit les tracés (µV/mm plus petit), −1 les réduit. */
  sensibilite(sens: 1 | -1): void {
    const r = this.#o.reglages;
    const v = palierVoisin(this.#o.config.sensibilite_uV_par_mm.paliers, r.uvParMmEeg, sens);
    if (v !== r.uvParMmEeg) this.#changerSens(v);
  }

  /** Ouvre ou ferme le menu des filtres (bouton « Filtres » ou touche F). */
  basculerFiltres(): void {
    const ouvrir = this.#menuFiltres.hidden;
    this.#menuFiltres.hidden = !ouvrir;
    this.#boutonFiltres.setAttribute("aria-expanded", String(ouvrir));
  }

  get filtresOuverts(): boolean {
    return !this.#menuFiltres.hidden;
  }

  basculerPage(): void {
    const r = this.#o.reglages;
    const centre = this.#debutS + r.pageS / 2;
    r.pageS = pageSuivante(r.pageS);
    this.#debutS = borner(centre - r.pageS / 2, this.#bornes());
    this.#boutonPage.blur();
    this.#o.surEvenement?.({ type: "longueur_page", pageS: r.pageS, debutS: this.#debutS });
    this.#majTextes();
    this.dessiner();
  }

  /** Page suivante (+1) ou précédente (−1) ; d'une demi-page si `demi`. */
  deplacer(sens: 1 | -1, demi: boolean): void {
    const pas = (demi ? 0.5 : 1) * this.#o.reglages.pageS;
    const nouveau = borner(this.#debutS + sens * pas, this.#bornes());
    if (nouveau === this.#debutS) return;
    this.#debutS = nouveau;
    const type = demi ? "demi_page" : sens > 0 ? "page_suivante" : "page_precedente";
    this.#o.surEvenement?.({ type, debutS: nouveau });
    this.dessiner();
  }

  /** Ouvre la page qui contient l'instant `tS` (clic sur la frise). */
  allerA(tS: number): void {
    const nouveau = pageContenant(tS, this.#o.reglages.pageS, this.#bornes());
    if (nouveau === this.#debutS) return;
    this.#debutS = nouveau;
    this.#o.surEvenement?.({ type: "frise", debutS: nouveau });
    this.dessiner();
  }

  recentrer(): void {
    this.#debutS = debutCentre(this.#o.reglages.pageS, this.#bornes());
    this.#o.surEvenement?.({ type: "recentrer", debutS: this.#debutS });
    this.dessiner();
  }

  /** Raccourcis de navigation ; renvoie vrai si la touche a été traitée. */
  touche(e: KeyboardEvent): boolean {
    if (e.ctrlKey || e.metaKey || e.altKey) return false;
    switch (e.key) {
      case "ArrowLeft":
        this.deplacer(-1, e.shiftKey);
        return true;
      case "ArrowRight":
        this.deplacer(1, e.shiftKey);
        return true;
      case "Home":
        this.recentrer();
        return true;
      case "ArrowUp":
        this.sensibilite(1);
        return true;
      case "ArrowDown":
        this.sensibilite(-1);
        return true;
      case "p":
      case "P":
        this.basculerPage();
        return true;
      case "f":
      case "F":
        this.basculerFiltres();
        return true;
      default:
        return false;
    }
  }

  dessiner(): void {
    const largeur = this.#zone.clientWidth;
    const hauteur = this.#zone.clientHeight;
    if (largeur === 0 || hauteur === 0) return;
    const dpr = window.devicePixelRatio || 1;
    this.#canvas.style.width = `${largeur}px`;
    this.#canvas.style.height = `${hauteur}px`;
    this.#canvas.width = Math.round(largeur * dpr);
    this.#canvas.height = Math.round(hauteur * dpr);
    const ctx = this.#canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const r = this.#o.reglages;
    this.#debutS = borner(this.#debutS, this.#bornes());
    dessiner(ctx, this.#o.signal.preparer(r.filtres), {
      largeur,
      hauteur,
      pxParMm: this.#o.pxParMm,
      uvParMmEeg: r.uvParMmEeg,
      uvParMmEcg: r.uvParMmEcg,
      debutS: this.#debutS,
      pageS: r.pageS,
    });
    const [avant, apres] = this.#o.config.fenetre_affichee_s;
    this.#frise.dessiner({
      minS: avant,
      maxS: apres,
      debutS: this.#debutS,
      pageS: r.pageS,
    });
    this.#pagesVues.add(`${r.pageS}:${this.#debutS}`);
    this.#majTextes();
  }

  detruire(): void {
    this.#observateur.disconnect();
    cancelAnimationFrame(this.#image);
    const ctx = this.#canvas.getContext("2d");
    ctx?.clearRect(0, 0, this.#canvas.width, this.#canvas.height);
    this.#canvas.width = 0;
    this.racine.remove();
  }
}
