// Ouverture d'un paquet (§ 6.1) : sélecteur de fichier et mot de passe, jamais stocké.
import { el } from "../dom";
import { ErreurPaquet, ouvrirPaquet, type Paquet } from "../relec/paquet";

export function ecranOuverture(surOuvert: (p: Paquet, fichier: File) => void): HTMLElement {
  const fichier = el("input", { type: "file", accept: ".relec", id: "fichier-paquet" });
  const mdp = el("input", {
    type: "password",
    id: "mot-de-passe",
    autocomplete: "off",
    spellcheck: false,
    "aria-describedby": "aide-mdp",
  });
  const message = el("p", { class: "message", role: "alert" });
  const ouvrir = el("button", { type: "submit" }, "Ouvrir");
  const formulaire = el(
    "form",
    { class: "ouverture" },
    el("h1", {}, "Relecture de la réactivité EEG"),
    el("label", { for: "fichier-paquet" }, "Paquet de relecture (.relec)"),
    fichier,
    el("label", { for: "mot-de-passe" }, "Mot de passe"),
    mdp,
    el(
      "p",
      { id: "aide-mdp", class: "aide" },
      "16 caractères ; majuscules ou minuscules ; tirets et espaces facultatifs. " +
        "Le mot de passe n'est jamais enregistré.",
    ),
    ouvrir,
    message,
  );
  formulaire.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = fichier.files?.[0];
    if (!f) {
      message.textContent = "Choisissez d'abord le fichier du paquet.";
      return;
    }
    ouvrir.disabled = true;
    message.textContent = "Ouverture…";
    try {
      const p = await ouvrirPaquet(f, mdp.value);
      mdp.value = "";
      message.textContent = "";
      surOuvert(p, f);
    } catch (err) {
      message.textContent =
        err instanceof ErreurPaquet ? err.message : "Ouverture impossible : paquet illisible.";
    } finally {
      ouvrir.disabled = false;
    }
  });
  return formulaire;
}
