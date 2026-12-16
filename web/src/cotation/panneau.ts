// Panneau de cotation (§ 6.4), toujours visible à droite du tracé.
// Étape 1 : la mise en page seulement ; les règles de saisie arrivent à l'étape 2.
import { el } from "../dom";

function bouton(texte: string, touche: string, classe = ""): HTMLButtonElement {
  return el(
    "button",
    { type: "button", class: `choix ${classe}`.trim(), "aria-pressed": "false" },
    el("span", {}, texte),
    el("kbd", {}, touche),
  );
}

export function creerPanneauCotation(): HTMLElement {
  const autre = el("input", {
    type: "text",
    class: "autre-texte",
    placeholder: "Décrivez en quelques mots",
    maxlength: 200,
    "aria-label": "Autre type : description",
    hidden: true,
    autocomplete: "off",
    spellcheck: false,
  });
  return el(
    "div",
    { class: "cotation" },
    el(
      "fieldset",
      {},
      el("legend", {}, "Réactivité EEG à la stimulation marquée ?"),
      el(
        "div",
        { class: "reponses" },
        bouton("Oui", "O", "oui"),
        bouton("Non", "N", "non"),
        bouton("Ininterprétable", "I", "ininterpretable"),
      ),
    ),
    el(
      "fieldset",
      { class: "types" },
      el("legend", {}, "Si oui : type (plusieurs choix possibles)"),
      bouton("Accélération du rythme de base", "A"),
      bouton("Ralentissement", "R"),
      bouton("SIRPIDs", "S"),
      bouton("Autre", "X"),
      autre,
    ),
    el(
      "fieldset",
      {},
      el("legend", {}, "Artefact"),
      bouton("Artefact", "T", "artefact"),
    ),
    el("p", { class: "message", role: "status" }),
    el(
      "div",
      { class: "actions" },
      el("button", { type: "button", class: "valider" }, "Valider ", el("kbd", {}, "Entrée")),
      el(
        "button",
        { type: "button", class: "rouvrir" },
        "Rouvrir la précédente ",
        el("kbd", {}, "Ctrl+Z"),
      ),
    ),
  );
}
