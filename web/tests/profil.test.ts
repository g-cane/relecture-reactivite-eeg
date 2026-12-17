// Profil (§ 6.1 et § 6.6) et consignes de l'annexe A.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { canonique } from "../src/journal/canonique";
import { CONSIGNES, EMPREINTE_CONSIGNES, texteConsignes } from "../src/consignes/consignes";
import { profilValable, validerProfil } from "../src/profil/profil";

const SAISIE = {
  initiales: "j.-m. d",
  specialite: "  Neurophysiologie   clinique ",
  annees_lecture_eeg: "12",
  eeg_reanimation_par_mois: "40",
  diu_eeg: "oui",
};

describe("profil", () => {
  it("normalise et valide la saisie d'un relecteur", () => {
    const p = validerProfil("L1", SAISIE);
    expect(p).toEqual({
      type: "lecteur",
      code: "L1",
      initiales: "JMD",
      specialite: "Neurophysiologie clinique",
      annees_lecture_eeg: 12,
      eeg_reanimation_par_mois: 40,
      diu_eeg: true,
    });
    expect(() => canonique(p)).not.toThrow();
    expect(profilValable(p, "L1")).toBe(true);
    expect(profilValable(p, "L2")).toBe(false);
    expect(profilValable(p, "CONS")).toBe(false);
  });

  it("refuse une saisie incomplète ou hors bornes", () => {
    for (const [k, v] of [
      ["initiales", "A"],
      ["initiales", "ABCDE"],
      ["initiales", "A1"],
      ["specialite", " "],
      ["annees_lecture_eeg", "2,5"],
      ["annees_lecture_eeg", "-1"],
      ["annees_lecture_eeg", "61"],
      ["eeg_reanimation_par_mois", ""],
      ["diu_eeg", ""],
    ]) {
      expect(() => validerProfil("L1", { ...SAISIE, [k as string]: v as string }), `${k}=${v}`).toThrow();
    }
  });

  it("consensus : seulement les initiales des deux relecteurs", () => {
    const p = validerProfil("CONS", { initiales_l1: "ab", initiales_l2: "C D", specialite: "ignorée" });
    expect(p).toEqual({ type: "consensus", code: "CONS", initiales_l1: "AB", initiales_l2: "CD" });
    expect(profilValable(p, "CONS")).toBe(true);
    expect(() => validerProfil("CONS", { initiales_l1: "AB", initiales_l2: "ab" })).toThrow();
  });
});

describe("consignes", () => {
  it("reprennent chaque point de l'annexe A du cahier des charges", () => {
    const cdc = readFileSync(new URL("../../CAHIER_DES_CHARGES.md", import.meta.url), "utf-8");
    const annexe = cdc.slice(cdc.indexOf("## Annexe A"), cdc.indexOf("## Annexes B et C"));
    const net = (t: string) =>
      t
        .replace(/[*]/g, "")
        .replace(/\s+/g, " ")
        .trim();
    const points = annexe
      .split("\n")
      .filter((l) => /^\s*- /.test(l))
      .map((l) => net(l.replace(/^\s*- /, "")));
    expect(points.length).toBe(CONSIGNES.length + CONSIGNES.reduce((n, c) => n + (c.sousPoints?.length ?? 0), 0));
    const app = net(texteConsignes());
    for (const p of points) expect(app, p).toContain(p);
    expect(EMPREINTE_CONSIGNES).toMatch(/^[0-9a-f]{64}$/);
  });

  it("portent la mention du texte validé, sans « à valider »", () => {
    const cdc = readFileSync(new URL("../../CAHIER_DES_CHARGES.md", import.meta.url), "utf-8");
    const annexe = cdc.slice(cdc.indexOf("## Annexe A"), cdc.indexOf("## Annexes B et C"));
    expect(annexe.split("\n")[0]).toBe(
      "## Annexe A : consignes aux relecteurs (affichées dans l'application ; texte validé le 17/12/2026)",
    );
    expect(annexe).not.toContain("à valider");
    const texte = texteConsignes();
    expect(texte.split("\n").slice(0, 2)).toEqual(["Consignes aux relecteurs", "Texte validé le 17/12/2026."]);
    expect(texte).not.toContain("à valider");
  });

  it("empreinte figée : toute modification du texte validé doit être délibérée", () => {
    const attendue = createHash("sha256").update(texteConsignes(), "utf8").digest("hex");
    expect(EMPREINTE_CONSIGNES).toBe(attendue);
    expect(EMPREINTE_CONSIGNES).toBe("80eb96a7d39bd28081c5b655399aac0731093bb734a75267cc4622d0e9059651");
  });
});
