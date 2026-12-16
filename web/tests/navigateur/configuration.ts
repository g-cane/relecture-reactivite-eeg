// Playwright : génère par Python le paquet d'interopérabilité et le paquet démo
// (dossiers temporaires). Les variables d'environnement posées ici sont visibles des workers.
import { rmSync } from "node:fs";
import { genererPaquetInterop, lancerPython } from "../outils/paquet_interop";

export default function configuration() {
  const interop = genererPaquetInterop();
  const demo = lancerPython("generer_paquet_demo.py", "relec-demo-");
  process.env.RELEC_INTEROP_DIR = interop;
  process.env.RELEC_DEMO_DIR = demo;
  return () => {
    for (const d of [interop, demo]) rmSync(d, { recursive: true, force: true });
  };
}
