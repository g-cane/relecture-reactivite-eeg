// Écran de fin de bloc (§ 6.5) et de fin de lecture, avec la progression (§ 6.7).
import { el } from "../dom";

export interface Progression {
  blocsTermines: number;
  nBlocs: number;
  restantes: number;
  /** Temps actif estimé pour finir, en ms (null : pas encore d'estimation). */
  estimationMs: number | null;
}

export function texteDuree(ms: number): string {
  const min = Math.max(1, Math.round(ms / 60_000));
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60);
  const m = min % 60;
  return m ? `${h} h ${String(m).padStart(2, "0")} min` : `${h} h`;
}

export function blocProgression(p: Progression): HTMLElement {
  return el(
    "dl",
    { class: "progression-lecture" },
    el("dt", {}, "Blocs terminés"),
    el("dd", {}, `${p.blocsTermines} / ${p.nBlocs}`),
    el("dt", {}, "Présentations restantes"),
    el("dd", {}, String(p.restantes)),
    el("dt", {}, "Temps de lecture restant estimé"),
    el("dd", {}, p.restantes === 0 ? "—" : p.estimationMs === null ? "pas encore estimé" : `environ ${texteDuree(p.estimationMs)}`),
  );
}

function boutonExport(surExporter: () => void): HTMLButtonElement {
  const b = el("button", { type: "button", class: "exporter" }, "Télécharger à nouveau l'export");
  b.addEventListener("click", surExporter);
  return b;
}

export function ecranFinBloc(o: {
  entrainement: boolean;
  bloc: number;
  nBlocs: number;
  finPlan: boolean;
  progression: Progression;
  surContinuer: () => void;
  surQuitter: () => void;
  surExporter: () => void;
}): HTMLElement {
  const titre = o.finPlan
    ? "Lecture terminée"
    : o.entrainement
      ? "Entraînement terminé"
      : `Bloc ${o.bloc}/${o.nBlocs} terminé`;
  const continuer = el("button", { type: "button", class: "valider" }, "Continuer");
  const quitter = el("button", { type: "button" }, "Quitter");
  continuer.addEventListener("click", () => {
    continuer.disabled = quitter.disabled = true;
    o.surContinuer();
  });
  quitter.addEventListener("click", () => {
    continuer.disabled = quitter.disabled = true;
    o.surQuitter();
  });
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
    blocProgression(o.progression),
    o.finPlan
      ? el("div", { class: "actions" }, boutonExport(o.surExporter))
      : el("div", { class: "actions" }, continuer, quitter, boutonExport(o.surExporter)),
  );
  queueMicrotask(() => (o.finPlan ? null : continuer.focus()));
  return racine;
}

export function ecranAuRevoir(o: { progression: Progression; surExporter: () => void }): HTMLElement {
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
    blocProgression(o.progression),
    el("div", { class: "actions" }, boutonExport(o.surExporter)),
  );
}
