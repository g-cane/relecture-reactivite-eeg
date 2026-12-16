// Écran de fin de bloc (§ 6.5) et de fin de lecture.
import { el } from "../dom";

export function ecranFinBloc(o: {
  entrainement: boolean;
  bloc: number;
  nBlocs: number;
  finPlan: boolean;
  surContinuer: () => void;
  surQuitter: () => void;
}): HTMLElement {
  const titre = o.finPlan
    ? "Lecture terminée"
    : o.entrainement
      ? "Entraînement terminé"
      : `Bloc ${o.bloc}/${o.nBlocs} terminé`;
  const continuer = el("button", { type: "button", class: "valider" }, "Continuer");
  const quitter = el("button", { type: "button" }, "Quitter");
  continuer.addEventListener("click", o.surContinuer);
  quitter.addEventListener("click", o.surQuitter);
  const racine = el(
    "section",
    { class: "fin-bloc" },
    el("h1", {}, titre),
    el(
      "p",
      {},
      "Le fichier d'export s'est téléchargé. Envoyez-le à Grégoire par la messagerie du CHU.",
    ),
    o.finPlan
      ? el("p", {}, "Merci : toutes les présentations de ce paquet sont cotées.")
      : el("p", {}, "Faites une pause avant le bloc suivant (de préférence pas plus de 3 blocs par jour)."),
    o.finPlan ? null : el("div", { class: "actions" }, continuer, quitter),
  );
  queueMicrotask(() => (o.finPlan ? null : continuer.focus()));
  return racine;
}

export function ecranAuRevoir(): HTMLElement {
  return el(
    "section",
    { class: "fin-bloc" },
    el("h1", {}, "À bientôt"),
    el(
      "p",
      {},
      "Votre progression est enregistrée dans ce navigateur. Pour reprendre, rechargez le " +
        "paquet et retapez le mot de passe.",
    ),
  );
}
