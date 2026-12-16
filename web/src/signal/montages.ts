// Montages (§ 6.3) : dérivations bipolaires A–B = V(A) − V(B), et l'ECG seul.
import definition from "./montages.json";

export type NomVoie = "Fp1" | "Fp2" | "T3" | "C3" | "C4" | "T4" | "O1" | "O2" | "ECG";

export const VOIES: readonly NomVoie[] = ["Fp1", "Fp2", "T3", "C3", "C4", "T4", "O1", "O2", "ECG"];

export interface Derivation {
  /** Libellé affiché à gauche de la trace, par exemple « Fp1–T3 ». */
  libelle: string;
  a: NomVoie;
  b: NomVoie | null;
  ecg: boolean;
}

export interface GroupeMontage {
  nom: string;
  derivations: Derivation[];
}

export const MONTAGES: readonly GroupeMontage[] = definition.groupes.map((g) => ({
  nom: g.nom,
  derivations: g.derivations.map(([a, b]) => ({
    libelle: b ? `${a}–${b}` : String(a),
    a: a as NomVoie,
    b: (b ?? null) as NomVoie | null,
    ecg: a === "ECG",
  })),
}));

export function indiceVoie(v: NomVoie): number {
  return VOIES.indexOf(v);
}

/** V(A) − V(B) (ou V(A) seul pour l'ECG), échantillon par échantillon. */
export function deriver(voies: readonly Float64Array[], d: Derivation): Float64Array {
  const a = voies[indiceVoie(d.a)];
  if (!a) throw new Error(`voie absente : ${d.a}`);
  if (d.b === null) return a;
  const b = voies[indiceVoie(d.b)];
  if (!b) throw new Error(`voie absente : ${d.b}`);
  const sortie = new Float64Array(a.length);
  for (let i = 0; i < a.length; i++) sortie[i] = (a[i] as number) - (b[i] as number);
  return sortie;
}
