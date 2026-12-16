// Vitest : données synthétiques produites par Python dans des dossiers temporaires,
// partagées par les tests (§ 9) : paquet d'interopérabilité, sorties de scipy et
// chaîne d'empreintes scellée par Python.
import { rmSync } from "node:fs";
import type { TestProject } from "vitest/node";
import { genererPaquetInterop, lancerPython } from "./outils/paquet_interop";

declare module "vitest" {
  export interface ProvidedContext {
    dossierInterop: string;
    dossierFiltres: string;
    dossierChaine: string;
  }
}

export default function setup(project: TestProject) {
  const dossiers = [
    genererPaquetInterop(),
    lancerPython("generer_references_filtres.py", "relec-filtres-"),
    lancerPython("generer_chaine_test.py", "relec-chaine-"),
  ];
  project.provide("dossierInterop", dossiers[0] as string);
  project.provide("dossierFiltres", dossiers[1] as string);
  project.provide("dossierChaine", dossiers[2] as string);
  return () => {
    for (const d of dossiers) rmSync(d, { recursive: true, force: true });
  };
}
