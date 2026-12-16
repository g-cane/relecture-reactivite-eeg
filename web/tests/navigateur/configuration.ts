// Playwright : génère par Python le paquet d'interopérabilité (dossier temporaire).
// Les variables d'environnement posées ici sont visibles des workers.
import { rmSync } from "node:fs";
import { genererPaquetInterop } from "../outils/paquet_interop";

export default function configuration() {
  const dossier = genererPaquetInterop();
  process.env.RELEC_INTEROP_DIR = dossier;
  return () => rmSync(dossier, { recursive: true, force: true });
}
