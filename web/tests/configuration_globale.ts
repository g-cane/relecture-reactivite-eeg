// Vitest : données synthétiques produites par Python dans des dossiers temporaires,
// partagées par les tests (§ 9) : paquet d'interopérabilité et sorties de scipy.
import { rmSync } from "node:fs";
import type { TestProject } from "vitest/node";
import { genererPaquetInterop, lancerPython } from "./outils/paquet_interop";

declare module "vitest" {
  export interface ProvidedContext {
    dossierInterop: string;
    dossierFiltres: string;
  }
}

export default function setup(project: TestProject) {
  const dossiers = [
    genererPaquetInterop(),
    lancerPython("generer_references_filtres.py", "relec-filtres-"),
  ];
  project.provide("dossierInterop", dossiers[0] as string);
  project.provide("dossierFiltres", dossiers[1] as string);
  return () => {
    for (const d of dossiers) rmSync(d, { recursive: true, force: true });
  };
}
