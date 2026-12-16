// Playwright : génère par Python le paquet d'interopérabilité et le paquet démo
// (dossiers temporaires). Les variables d'environnement posées ici sont visibles des workers.
import { rmSync } from "node:fs";
import { genererPaquetInterop, lancerPython } from "../outils/paquet_interop";

export default function configuration() {
  const interop = genererPaquetInterop();
  const demo = lancerPython("generer_paquet_demo.py", "relec-demo-");
  const cons = lancerPython("generer_paquet_demo.py", "relec-demo-cons-", "--lecteur", "CONS");
  const version = lancerPython("generer_paquet_demo.py", "relec-demo-version-", "--version-attendue", "9.9.9");
  process.env.RELEC_INTEROP_DIR = interop;
  process.env.RELEC_DEMO_DIR = demo;
  process.env.RELEC_DEMO_CONS_DIR = cons;
  process.env.RELEC_DEMO_VERSION_DIR = version;
  return () => {
    for (const d of [interop, demo, cons, version]) rmSync(d, { recursive: true, force: true });
  };
}
