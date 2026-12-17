// Mode démo (§ 6.1) : le paquet synthétique paquet_demo.relec, servi par le site
// lui-même. Son mot de passe est affiché, et l'utilisateur le tape : la démo fait
// parcourir le vrai chemin, saisie comprise.
import { el } from "../dom";
import { ErreurPaquet, ouvrirPaquet, type Paquet } from "../relec/paquet";
import { ErreurOuverture } from "./ouverture";

export const MOT_DE_PASSE_DEMO = "ESSA-RELE-CTUR-DEMX";
export const URL_PAQUET_DEMO = "paquet_demo.relec";

export function ecranDemo(
  surOuvert: (p: Paquet, fichier: Blob, sauvegarde: null) => Promise<void>,
  surRetour: () => void,
): HTMLElement {
  const mdp = el("input", { type: "password", id: "mot-de-passe-demo", autocomplete: "off", spellcheck: false });
  const message = el("p", { class: "message", role: "alert" });
  const ouvrir = el("button", { type: "submit", class: "valider" }, "Ouvrir la démonstration");
  const retour = el("button", { type: "button" }, "Retour");
  retour.addEventListener("click", surRetour);
  const formulaire = el(
    "form",
    { class: "ouverture demo" },
    el("h1", {}, "Démonstration"),
    el(
      "p",
      {},
      "Ce paquet ne contient que des signaux simulés : aucune donnée de patient. Il permet " +
        "d'essayer tout le parcours, de la saisie du mot de passe à l'export.",
    ),
    el("p", {}, "Mot de passe de la démonstration, à recopier ci-dessous :"),
    el("p", { class: "mot-de-passe-affiche" }, el("code", {}, MOT_DE_PASSE_DEMO)),
    el("label", { for: "mot-de-passe-demo" }, "Mot de passe"),
    mdp,
    el("div", { class: "actions" }, ouvrir, retour),
    message,
  );
  formulaire.addEventListener("submit", async (e) => {
    e.preventDefault();
    ouvrir.disabled = true;
    message.textContent = "Chargement de la démonstration…";
    try {
      const r = await fetch(URL_PAQUET_DEMO, { cache: "no-store" });
      if (!r.ok) throw new ErreurOuverture("Paquet de démonstration introuvable sur ce site.");
      const fichier = await r.blob();
      const p = await ouvrirPaquet(fichier, mdp.value);
      mdp.value = "";
      await surOuvert(p, fichier, null);
      message.textContent = "";
    } catch (err) {
      message.textContent =
        err instanceof ErreurPaquet || err instanceof ErreurOuverture
          ? err.message
          : "Ouverture impossible : paquet de démonstration illisible.";
    } finally {
      ouvrir.disabled = false;
    }
  });
  queueMicrotask(() => mdp.focus());
  return formulaire;
}
