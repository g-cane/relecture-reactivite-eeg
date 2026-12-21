// Point d'entrée de l'application.
import { Application } from "./app";
import { surveillerZoom } from "./signal/calibration";
import "./style.css";

const racine = document.getElementById("app") as HTMLElement;
const application = new Application(racine);
surveillerZoom((dpr) => application.zoomModifie(dpr));
application.demarrer();
