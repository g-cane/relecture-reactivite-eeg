// Point d'entrée de l'application.
import { Application } from "./app";
import { el } from "./dom";
import { surveillerLargeur } from "./ecrans/largeur";
import { surveillerZoom } from "./signal/calibration";
import "./style.css";

const racine = document.getElementById("app") as HTMLElement;
const application = new Application(racine);
const largeur = surveillerLargeur((l, etroite) => application.largeurFenetre(l, etroite));
application.surBaseDeTemps = (mmParS) => largeur.baseDeTemps(mmParS);
surveillerZoom((dpr) => {
  application.zoomModifie(dpr);
  racine.prepend(
    el(
      "div",
      { class: "bandeau-avertissement", role: "alert" },
      "Le zoom du navigateur a changé : remettez-le à 100 % (Ctrl+0) ou refaites la calibration.",
    ),
  );
});
application.demarrer();
