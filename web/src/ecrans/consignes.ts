// Consignes de l'annexe A, à lire et à valider (§ 6.1).
import { CONSIGNES } from "../consignes/consignes";
import { el } from "../dom";

export function listeConsignes(): HTMLElement {
  return el(
    "ul",
    { class: "liste-consignes" },
    ...CONSIGNES.map((c) =>
      el(
        "li",
        {},
        el("strong", {}, c.titre),
        ` ${c.texte}`,
        c.sousPoints ? el("ul", {}, ...c.sousPoints.map((x) => el("li", {}, x))) : null,
      ),
    ),
  );
}

export function ecranConsignes(surValide: () => void): HTMLElement {
  const case_ = el("input", { type: "checkbox", id: "consignes-lues" });
  const bouton = el("button", { type: "button", class: "valider", disabled: true }, "Commencer la lecture");
  case_.addEventListener("change", () => (bouton.disabled = !case_.checked));
  bouton.addEventListener("click", () => {
    if (case_.checked) surValide();
  });
  return el(
    "section",
    { class: "consignes" },
    el("h1", {}, "Consignes"),
    listeConsignes(),
    el("label", { class: "case" }, case_, " J'ai lu et compris ces consignes."),
    bouton,
  );
}
