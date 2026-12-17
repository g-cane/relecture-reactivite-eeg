// Panneau de cotation (§ 6.4), toujours visible à droite du tracé : souris et clavier.
import { el } from "../dom";
import {
  basculerArtefact,
  basculerType,
  choisirReponse,
  ecrireAutre,
  type EtatCotation,
  etatVide,
  LONGUEUR_AUTRE_MAX,
  messageIncomplet,
  type Reponse,
  type TypeReactivite,
  typesActifs,
} from "./regles";

function bouton(texte: string, touche: string): HTMLButtonElement {
  return el(
    "button",
    { type: "button", class: "choix", "aria-pressed": "false" },
    el("span", {}, texte),
    el("kbd", {}, touche),
  );
}

export interface RappelsPanneau {
  /** La cotation complète est validée (Entrée ou bouton). */
  surValider: (e: EtatCotation) => void;
  surRouvrir: () => void;
  /** Chaque changement de la cotation en cours (pour le journal). */
  surChangement?: (e: EtatCotation) => void;
}

export class PanneauCotation {
  readonly racine: HTMLElement;
  #etat: EtatCotation = etatVide();
  readonly #rappels: RappelsPanneau;
  readonly #reponses: Record<Reponse, HTMLButtonElement>;
  readonly #types: Record<TypeReactivite, HTMLButtonElement>;
  readonly #artefact: HTMLButtonElement;
  readonly #autre: HTMLInputElement;
  readonly #message: HTMLElement;
  readonly #rouvrir: HTMLButtonElement;

  constructor(rappels: RappelsPanneau) {
    this.#rappels = rappels;
    this.#reponses = {
      oui: bouton("Oui", "O"),
      non: bouton("Non", "N"),
      ininterpretable: bouton("Ininterprétable", "I"),
    };
    this.#types = {
      acceleration: bouton("Accélération du rythme de base", "A"),
      ralentissement: bouton("Ralentissement", "R"),
      sirpids: bouton("SIRPIDs", "S"),
      autre: bouton("Autre", "X"),
    };
    this.#artefact = bouton("Artefact", "T");
    this.#autre = el("input", {
      type: "text",
      class: "autre-texte",
      placeholder: "Décrivez en quelques mots",
      maxlength: LONGUEUR_AUTRE_MAX,
      "aria-label": "Autre type : description",
      autocomplete: "off",
      spellcheck: false,
    });
    this.#message = el("p", { class: "message", role: "status", "aria-live": "polite" });
    const valider = el("button", { type: "button", class: "valider" }, "Valider ", el("kbd", {}, "Entrée"));
    this.#rouvrir = el(
      "button",
      { type: "button", class: "rouvrir" },
      "Rouvrir la précédente ",
      el("kbd", {}, "Ctrl+Z"),
    );

    for (const [r, b] of Object.entries(this.#reponses)) {
      b.addEventListener("click", () => this.appliquer({ type: "reponse", reponse: r as Reponse }));
    }
    for (const [t, b] of Object.entries(this.#types)) {
      b.addEventListener("click", () => this.appliquer({ type: "type", t: t as TypeReactivite }));
    }
    this.#artefact.addEventListener("click", () => this.appliquer({ type: "artefact" }));
    this.#autre.addEventListener("input", () => {
      this.#etat = ecrireAutre(this.#etat, this.#autre.value);
      this.#changement();
    });
    this.#autre.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        this.valider();
      } else if (e.key === "Escape") {
        e.preventDefault();
        this.#autre.blur();
      }
    });
    valider.addEventListener("click", () => this.valider());
    this.#rouvrir.addEventListener("click", () => {
      this.#rouvrir.blur();
      this.#rappels.surRouvrir();
    });

    this.racine = el(
      "div",
      { class: "cotation" },
      el(
        "fieldset",
        {},
        el("legend", {}, "Réactivité EEG à la stimulation marquée ?"),
        el("div", { class: "reponses" }, ...Object.values(this.#reponses)),
      ),
      el(
        "fieldset",
        { class: "types" },
        el("legend", {}, "Si oui : type (plusieurs choix possibles)"),
        ...Object.values(this.#types),
        this.#autre,
      ),
      el("fieldset", {}, el("legend", {}, "Artefact"), this.#artefact),
      this.#message,
      el("div", { class: "actions" }, valider, this.#rouvrir),
    );
    this.#rendre();
  }

  get etat(): EtatCotation {
    return this.#etat;
  }

  /** Remet le panneau dans un état donné (nouveau segment, ou cotation rouverte). */
  charger(e: EtatCotation = etatVide()): void {
    this.#etat = e;
    this.#autre.value = e.autreTexte;
    this.#message.textContent = "";
    this.#rendre();
  }

  /** Affiche un message sous les boutons (par exemple : validation momentanément impossible). */
  signaler(texte: string): void {
    this.#message.textContent = texte;
  }

  /** Active ou grise « Rouvrir la précédente ». */
  set rouvrirPossible(v: boolean) {
    this.#rouvrir.disabled = !v;
  }

  appliquer(a: { type: "reponse"; reponse: Reponse } | { type: "type"; t: TypeReactivite } | { type: "artefact" }): void {
    const avant = this.#etat;
    if (a.type === "reponse") this.#etat = choisirReponse(avant, a.reponse);
    else if (a.type === "type") this.#etat = basculerType(avant, a.t);
    else this.#etat = basculerArtefact(avant);
    if (this.#etat === avant) return;
    for (const b of this.racine.querySelectorAll("button")) b.blur();
    this.#message.textContent = "";
    this.#rendre();
    if (a.type === "type" && a.t === "autre" && this.#etat.types.has("autre")) this.#autre.focus();
    this.#changement();
  }

  valider(): void {
    const m = messageIncomplet(this.#etat);
    if (m) {
      this.#message.textContent = m;
      return;
    }
    this.#rappels.surValider(this.#etat);
  }

  #changement(): void {
    this.#rappels.surChangement?.(this.#etat);
  }

  #rendre(): void {
    const e = this.#etat;
    for (const [r, b] of Object.entries(this.#reponses)) {
      b.setAttribute("aria-pressed", String(e.reponse === r));
    }
    const actifs = typesActifs(e);
    for (const [t, b] of Object.entries(this.#types)) {
      b.disabled = !actifs;
      b.setAttribute("aria-pressed", String(e.types.has(t as TypeReactivite)));
    }
    this.#autre.hidden = !e.types.has("autre");
    this.#artefact.setAttribute("aria-pressed", String(e.artefact));
  }
}
