// Vitest : un paquet .relec produit par Python, partagé par les tests (§ 9).
import { rmSync } from "node:fs";
import type { TestProject } from "vitest/node";
import { genererPaquetInterop } from "./outils/paquet_interop";

declare module "vitest" {
  export interface ProvidedContext {
    dossierInterop: string;
  }
}

export default function setup(project: TestProject) {
  const dossier = genererPaquetInterop();
  project.provide("dossierInterop", dossier);
  return () => rmSync(dossier, { recursive: true, force: true });
}
