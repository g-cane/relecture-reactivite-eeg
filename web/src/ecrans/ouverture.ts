// Ouverture d'un paquet (§ 6.1) : sélecteur de fichier et mot de passe, jamais
// stocké ; sauvegarde à importer, facultative (§ 6.7).
import { el } from "../dom";
import { ErreurPaquet, ouvrirPaquet, type Paquet } from "../relec/paquet";
import { COMMIT_APP, VERSION_APP } from "../version";

/** Erreur dont le message s'affiche tel quel sur l'écran d'ouverture. */
export class ErreurOuverture extends Error {}

export function ecranOuverture(
  surOuvert: (p: Paquet, fichier: Blob, sauvegarde: File | null) => Promise<void>,
  surDemo?: () => void,
): HTMLElement {
  const demo = el("button", { type: "button", class: "lien-demo" }, "Essayer avec le paquet de démonstration");
  if (surDemo) demo.addEventListener("click", surDemo);
  const fichier = el("input", { type: "file", accept: ".relec", id: "fichier-paquet" });
  const mdp = el("input", {
    type: "password",
    id: "mot-de-passe",
    autocomplete: "off",
    spellcheck: false,
    "aria-describedby": "aide-mdp",
  });
  const sauvegarde = el("input", {
    type: "file",
    accept: ".json,application/json",
    id: "fichier-sauvegarde",
    "aria-describedby": "aide-sauvegarde",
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
    el(
      "details",
      { class: "import" },
      el("summary", {}, "Reprendre sur un autre ordinateur ou un autre navigateur"),
      el("label", { for: "fichier-sauvegarde" }, "Dernier export (.json), facultatif"),
      sauvegarde,
      el(
        "p",
        { id: "aide-sauvegarde", class: "aide" },
        "Choisissez le dernier fichier d'export de ce paquet : la lecture reprendra là où " +
          "il s'arrête. Sans fichier, la lecture reprend d'après ce navigateur.",
      ),
    ),
    ouvrir,
    message,
    surDemo ? demo : null,
    el(
      "p",
      { class: "aide" },
      el("a", { href: "./guide_relecteur.html", target: "_blank", rel: "noopener noreferrer" }, "Guide du relecteur"),
      " (2 pages, imprimable).",
    ),
    el("p", { class: "aide version-app" }, `Version ${VERSION_APP} (${COMMIT_APP.slice(0, 7)})`),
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
      await surOuvert(p, f, sauvegarde.files?.[0] ?? null);
      message.textContent = "";
    } catch (err) {
      message.textContent =
        err instanceof ErreurPaquet || err instanceof ErreurOuverture
          ? err.message
          : "Ouverture impossible : paquet illisible.";
    } finally {
      ouvrir.disabled = false;
    }
  });
  return formulaire;
}
