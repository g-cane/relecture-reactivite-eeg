// Point d'entrée de l'application. L'interface de lecture arrive au jalon J4.
import { VERSION_APP } from "./version";
import "./style.css";

const racine = document.getElementById("app");
if (racine) {
  const titre = document.createElement("h1");
  titre.textContent = "Relecture de la réactivité EEG";
  const texte = document.createElement("p");
  texte.textContent = `Version ${VERSION_APP} — application en cours de construction.`;
  racine.append(titre, texte);
}
