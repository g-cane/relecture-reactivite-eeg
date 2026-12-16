// Montages (§ 9) : la différence A − B, l'ordre d'affichage, et la négativité vers le haut.
import { describe, expect, it } from "vitest";
import { ordonnee } from "../src/lecture/geometrie";
import { deriver, MONTAGES, VOIES } from "../src/signal/montages";

describe("montages", () => {
  it("affiche longitudinal (8), transverse (5) puis ECG, dans cet ordre", () => {
    expect(MONTAGES.map((g) => g.nom)).toEqual(["longitudinal_8", "transverse_5", "ecg"]);
    expect(MONTAGES.map((g) => g.derivations.map((d) => d.libelle))).toEqual([
      ["Fp1–T3", "T3–O1", "Fp1–C3", "C3–O1", "Fp2–C4", "C4–O2", "Fp2–T4", "T4–O2"],
      ["Fp1–Fp2", "T3–C3", "C3–C4", "C4–T4", "O1–O2"],
      ["ECG"],
    ]);
  });

  it("calcule V(A) − V(B)", () => {
    const voies = VOIES.map((_, k) => Float64Array.from([k, 10 * k, -k]));
    const fp1T3 = MONTAGES[0]?.derivations[0];
    expect(fp1T3).toBeDefined();
    // Fp1 = voie 0, T3 = voie 2
    expect(Array.from(deriver(voies, fp1T3!))).toEqual([0 - 2, 0 - 20, 0 + 2]);
    const ecg = MONTAGES[2]?.derivations[0];
    expect(Array.from(deriver(voies, ecg!))).toEqual([8, 80, -8]);
  });

  it("dessine la négativité vers le haut", () => {
    const base = 100;
    expect(ordonnee(base, -50, 4, 10)).toBeLessThan(base);
    expect(ordonnee(base, 50, 4, 10)).toBeGreaterThan(base);
    expect(ordonnee(base, -50, 4, 10)).toBe(80); // 50 µV à 10 µV/mm = 5 mm = 20 px
  });
});
