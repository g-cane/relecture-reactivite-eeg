// Écran de verrouillage (§ 6.5) : après 15 min d'inactivité, le signal et la clé sont
// effacés ; le mot de passe est redemandé. Un mauvais mot de passe laisse l'écran
// verrouillé, sans perte.
import { el } from "../dom";

export function ecranVerrou(minutes: number, surDeverrouiller: (mdp: string) => Promise<string | null>): HTMLElement {
  const mdp = el("input", { type: "password", id: "mot-de-passe-verrou", autocomplete: "off", spellcheck: false });
  const message = el("p", { class: "message", role: "alert" });
  const bouton = el("button", { type: "submit", class: "valider" }, "Déverrouiller");
  const formulaire = el(
    "form",
    { class: "ouverture verrou" },
    el("h1", {}, "Lecture verrouillée"),
    el(
      "p",
      {},
      `Aucune activité depuis ${minutes} min : le signal a été effacé de la mémoire. ` +
        "Retapez le mot de passe du paquet pour reprendre là où vous en étiez. Vos cotations sont enregistrées.",
    ),
    el("label", { for: "mot-de-passe-verrou" }, "Mot de passe"),
    mdp,
    bouton,
    message,
  );
  formulaire.addEventListener("submit", async (e) => {
    e.preventDefault();
    bouton.disabled = true;
    message.textContent = "Vérification…";
    const erreur = await surDeverrouiller(mdp.value);
    mdp.value = "";
    bouton.disabled = false;
    message.textContent = erreur ?? "";
    if (erreur) mdp.focus();
  });
  queueMicrotask(() => mdp.focus());
  return formulaire;
}
