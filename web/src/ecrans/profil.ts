// Profil (§ 6.1), une fois par lecteur et par navigateur. Pour la séance de
// consensus (code CONS), seulement les initiales des deux relecteurs (§ 6.6).
import { el } from "../dom";
import { CODE_CONSENSUS, type Profil, validerProfil } from "../profil/profil";

function champ(id: string, libelle: string, attributs: Record<string, string | number | boolean> = {}): HTMLElement[] {
  return [el("label", { for: id }, libelle), el("input", { id, name: id, autocomplete: "off", ...attributs })];
}

export function ecranProfil(code: string, surValide: (p: Profil) => void): HTMLElement {
  const consensus = code === CODE_CONSENSUS;
  const message = el("p", { class: "message", role: "alert" });
  const champs = consensus
    ? [
        el(
          "p",
          {},
          "Séance de consensus : les deux relecteurs cotent ensemble, devant le même écran. " +
            "Renseignez vos initiales.",
        ),
        ...champ("initiales_l1", "Initiales de L1", { type: "text", maxlength: 6, spellcheck: false }),
        ...champ("initiales_l2", "Initiales de L2", { type: "text", maxlength: 6, spellcheck: false }),
      ]
    : [
        ...champ("initiales", "Initiales", { type: "text", maxlength: 6, spellcheck: false }),
        ...champ("specialite", "Spécialité", { type: "text", maxlength: 80 }),
        ...champ("annees_lecture_eeg", "Années de lecture d'EEG", { type: "text", inputmode: "numeric", maxlength: 2 }),
        ...champ("eeg_reanimation_par_mois", "EEG de réanimation lus par mois (environ)", {
          type: "text",
          inputmode: "numeric",
          maxlength: 4,
        }),
        el(
          "fieldset",
          { class: "oui-non" },
          el("legend", {}, "DIU d'EEG"),
          el("label", {}, el("input", { type: "radio", name: "diu_eeg", value: "oui" }), " oui"),
          el("label", {}, el("input", { type: "radio", name: "diu_eeg", value: "non" }), " non"),
        ),
      ];
  const formulaire = el(
    "form",
    { class: "ouverture profil" },
    el("h1", {}, consensus ? "Consensus" : "Votre profil"),
    el("p", { class: "aide" }, `Code : ${code}. Ces informations ne sont demandées qu'une fois dans ce navigateur.`),
    ...champs,
    el("button", { type: "submit", class: "valider" }, "Enregistrer"),
    message,
  );
  formulaire.addEventListener("submit", (e) => {
    e.preventDefault();
    const saisie: Record<string, string> = {};
    for (const [k, v] of new FormData(formulaire)) saisie[k] = String(v);
    try {
      surValide(validerProfil(code, saisie));
    } catch (err) {
      message.textContent = err instanceof Error ? err.message : String(err);
    }
  });
  queueMicrotask(() => formulaire.querySelector("input")?.focus());
  return formulaire;
}
