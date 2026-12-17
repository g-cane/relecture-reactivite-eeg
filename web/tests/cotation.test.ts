// Règles de validation de la cotation et raccourcis (§ 6.4, § 9).
import { describe, expect, it } from "vitest";
import {
  actionDeTouche,
  basculerArtefact,
  basculerType,
  choisirReponse,
  ecrireAutre,
  etatVide,
  messageIncomplet,
} from "../src/cotation/regles";

const touche = (key: string, mod: Partial<{ ctrlKey: boolean; metaKey: boolean; altKey: boolean }> = {}) =>
  actionDeTouche({ key, ctrlKey: false, metaKey: false, altKey: false, ...mod });

describe("règles de cotation", () => {
  it("refuse une cotation sans réponse", () => {
    expect(messageIncomplet(etatVide())).toMatch(/Oui, Non ou Ininterprétable/);
  });

  it("exige au moins un type si oui", () => {
    const e = choisirReponse(etatVide(), "oui");
    expect(messageIncomplet(e)).toMatch(/au moins un type/);
    expect(messageIncomplet(basculerType(e, "sirpids"))).toBeNull();
  });

  it("exige un texte si « Autre »", () => {
    let e = basculerType(choisirReponse(etatVide(), "oui"), "autre");
    expect(messageIncomplet(e)).toMatch(/Autre/);
    e = ecrireAutre(e, "   ");
    expect(messageIncomplet(e)).toMatch(/Autre/);
    e = ecrireAutre(e, "pointes lentes");
    expect(messageIncomplet(e)).toBeNull();
    expect(ecrireAutre(e, "x".repeat(500)).autreTexte).toHaveLength(200);
  });

  it("grise et efface les types si non ou ininterprétable", () => {
    const oui = basculerType(choisirReponse(etatVide(), "oui"), "acceleration");
    const non = choisirReponse(oui, "non");
    expect(non.types.size).toBe(0);
    expect(basculerType(non, "ralentissement")).toBe(non);
    expect(messageIncomplet(non)).toBeNull();
    expect(messageIncomplet(choisirReponse(oui, "ininterpretable"))).toBeNull();
  });

  it("l'artefact est facultatif et toujours actif", () => {
    const e = basculerArtefact(choisirReponse(etatVide(), "non"));
    expect(e.artefact).toBe(true);
    expect(messageIncomplet(e)).toBeNull();
    expect(basculerArtefact(etatVide()).artefact).toBe(true);
  });

  it("plusieurs types possibles ; un second appui retire le type", () => {
    let e = choisirReponse(etatVide(), "oui");
    e = basculerType(basculerType(e, "acceleration"), "ralentissement");
    expect([...e.types].sort()).toEqual(["acceleration", "ralentissement"]);
    expect([...basculerType(e, "acceleration").types]).toEqual(["ralentissement"]);
  });
});

describe("raccourcis", () => {
  it("lettres, majuscules ou minuscules", () => {
    expect(touche("o")).toEqual({ type: "reponse", reponse: "oui" });
    expect(touche("N")).toEqual({ type: "reponse", reponse: "non" });
    expect(touche("i")).toEqual({ type: "reponse", reponse: "ininterpretable" });
    expect(touche("a")).toEqual({ type: "type", t: "acceleration" });
    expect(touche("r")).toEqual({ type: "type", t: "ralentissement" });
    expect(touche("s")).toEqual({ type: "type", t: "sirpids" });
    expect(touche("X")).toEqual({ type: "type", t: "autre" });
    expect(touche("t")).toEqual({ type: "artefact" });
    expect(touche("Enter")).toEqual({ type: "valider" });
    expect(touche("Escape")).toEqual({ type: "pause" });
    expect(touche("z", { ctrlKey: true })).toEqual({ type: "rouvrir" });
    expect(touche("Z", { metaKey: true })).toEqual({ type: "rouvrir" });
  });

  it("aucun raccourci sur les chiffres ni sur les caractères de la rangée du haut AZERTY", () => {
    for (const k of [..."0123456789", ..."&é\"'(-è_çà)="]) expect(touche(k)).toBeNull();
  });

  it("ignore les combinaisons avec Ctrl, Alt ou Méta (sauf Ctrl+Z)", () => {
    expect(touche("o", { ctrlKey: true })).toBeNull();
    expect(touche("o", { altKey: true })).toBeNull();
    expect(touche("z", { ctrlKey: true, altKey: true })).toBeNull();
  });
});
