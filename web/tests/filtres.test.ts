// Filtres d'affichage (§ 9) : écart < 1 % avec scipy.signal.sosfiltfilt, pour chaque réglage.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, inject, it } from "vitest";
import table from "../src/signal/filtres_sos.json";
import { cleReglage, coefficients, decrireFiltres, filtfilt, filtrer } from "../src/signal/filtres";

const dossier = inject("dossierFiltres");
const refs = JSON.parse(readFileSync(join(dossier, "references.json"), "utf-8")) as {
  n: number;
  references: Record<string, string>;
};

function lireF64(nom: string): Float64Array {
  const b = readFileSync(join(dossier, nom));
  return new Float64Array(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength));
}

const x = lireF64("signal.f64");

describe("filtres", () => {
  it("couvre tous les réglages proposés (4 passe-haut × 4 passe-bas × coupe-bande)", () => {
    expect(Object.keys(table.reglages)).toHaveLength(32);
    expect(Object.keys(refs.references).sort()).toEqual(Object.keys(table.reglages).sort());
  });

  it.each(Object.keys(table.reglages))("réglage %s : écart < 1 % avec scipy", (cle) => {
    const ref = lireF64(refs.references[cle] as string);
    const y = filtfilt(table.reglages[cle as keyof typeof table.reglages], x);
    let ecartMax = 0;
    let amplitude = 0;
    for (let i = 0; i < ref.length; i++) {
      ecartMax = Math.max(ecartMax, Math.abs((y[i] as number) - (ref[i] as number)));
      amplitude = Math.max(amplitude, Math.abs(ref[i] as number));
    }
    expect(y.length).toBe(ref.length);
    expect(ecartMax / amplitude).toBeLessThan(0.01);
    expect(ecartMax / amplitude).toBeLessThan(1e-9); // en pratique : à l'arrondi près
  });

  it("ne modifie pas le signal d'entrée", () => {
    const copie = x.slice();
    filtrer({ passeHautHz: 0.5, passeBasHz: 70, coupeBande: true }, x);
    expect(x).toEqual(copie);
  });

  it("refuse un réglage inconnu et un signal trop court", () => {
    expect(() => coefficients({ passeHautHz: 3, passeBasHz: 70, coupeBande: true })).toThrow();
    const c = coefficients({ passeHautHz: 0.5, passeBasHz: 70, coupeBande: true });
    expect(() => filtfilt(c, new Float64Array(c.padlen))).toThrow();
  });

  it("clé identique à celle de Python ; description du bouton des filtres", () => {
    expect(cleReglage({ passeHautHz: 0.16, passeBasHz: 35, coupeBande: false })).toBe("0.16|35|0");
    expect(decrireFiltres({ passeHautHz: 0.5, passeBasHz: 70, coupeBande: true })).toBe("0,5–70 Hz · 50 Hz");
    expect(decrireFiltres({ passeHautHz: 0.16, passeBasHz: 15, coupeBande: false })).toBe("0,16–15 Hz");
  });
});
