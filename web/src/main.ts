// Point d'entrée : ouverture du paquet, calibration, puis écran de lecture.
// Étape 1 de J4 : affichage du premier segment du plan (cotation et
// enchaînement des segments à l'étape 2 ; stockage à l'étape 3).
import { creerPanneauCotation } from "./cotation/panneau";
import { el } from "./dom";
import { ecranCalibration } from "./ecrans/calibration";
import { surveillerLargeur } from "./ecrans/largeur";
import { ecranOuverture } from "./ecrans/ouverture";
import { EcranLecture, type Position } from "./lecture/ecran";
import { lireConfigLecture, reglagesInitiaux } from "./lecture/reglages";
import { PreparateurSignal } from "./lecture/signal";
import type { Paquet } from "./relec/paquet";
import { type Calibration, calibrationValable, surveillerZoom } from "./signal/calibration";
import "./style.css";
import { VERSION_APP } from "./version";

const racine = document.getElementById("app") as HTMLElement;
let calibration: Calibration | null = null;
let ecran: EcranLecture | null = null;

function afficher(...noeuds: Node[]): void {
  racine.replaceChildren(...noeuds);
}

function estChampTexte(cible: EventTarget | null): boolean {
  return (
    cible instanceof HTMLTextAreaElement ||
    (cible instanceof HTMLInputElement && ["text", "password", "search"].includes(cible.type))
  );
}

window.addEventListener(
  "keydown",
  (e) => {
    if (!ecran || estChampTexte(e.target)) return;
    if (ecran.touche(e) || ["Enter", " ", "ArrowUp", "ArrowDown"].includes(e.key)) {
      e.preventDefault();
    }
  },
  { capture: true },
);

function position(p: Paquet, rang: number): Position {
  const plan = p.index.plan;
  const ligne = plan[rang];
  if (!ligne) throw new Error("plan vide");
  const memeBloc = plan.filter((l) => l.bloc === ligne.bloc);
  return {
    phase: p.index.phase,
    bloc: ligne.bloc,
    nBlocs: Math.max(...plan.map((l) => l.bloc)),
    rangDansBloc: memeBloc.indexOf(ligne) + 1,
    nDansBloc: memeBloc.length,
    entrainement: ligne.entrainement,
    progression: rang / plan.length,
  };
}

async function lire(p: Paquet): Promise<void> {
  const config = lireConfigLecture(p.index.config_lecture);
  const ligne = p.index.plan[0];
  if (!ligne) throw new Error("plan vide");
  const segment = await p.lireSegment(ligne.store_id);
  const signal = new PreparateurSignal(segment);
  segment.effacer();
  ecran = new EcranLecture({
    config,
    reglages: reglagesInitiaux(config),
    pxParMm: (calibration as Calibration).pxParMm,
    position: position(p, 0),
    signal,
    ecgPresent: segment.meta.ecg_present,
    dureeStimS: segment.meta.duree_stim_s,
    panneau: creerPanneauCotation(),
  });
  const avertissement =
    p.index.version_app_attendue !== VERSION_APP
      ? el(
          "div",
          { class: "bandeau-avertissement", role: "alert" },
          `Attention : ce paquet attend la version ${p.index.version_app_attendue} de ` +
            `l'application, et vous utilisez la version ${VERSION_APP}. Prévenez Grégoire.`,
        )
      : null;
  afficher(...(avertissement ? [avertissement] : []), ecran.racine);
  ecran.dessiner();
}

function apresOuverture(p: Paquet): void {
  if (calibrationValable(calibration, window.devicePixelRatio || 1)) {
    void lire(p);
    return;
  }
  afficher(
    ecranCalibration(calibration, (c) => {
      calibration = c;
      void lire(p);
    }),
  );
}

surveillerLargeur();
surveillerZoom(() => {
  if (ecran && !calibrationValable(calibration, window.devicePixelRatio || 1)) {
    racine.prepend(
      el(
        "div",
        { class: "bandeau-avertissement", role: "alert" },
        "Le zoom du navigateur a changé : remettez-le à 100 % (Ctrl+0) ou refaites la calibration.",
      ),
    );
  }
});
afficher(ecranOuverture((p) => apresOuverture(p)));
