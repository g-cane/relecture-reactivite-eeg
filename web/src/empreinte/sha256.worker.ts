// Web Worker : SHA-256 d'un fichier, par tranches (voir sha256.ts).
import { hacherSource } from "./flux";
import type { MessageWorker } from "./sha256";

self.onmessage = async (ev: MessageEvent<Blob>) => {
  let reponse: MessageWorker;
  try {
    reponse = { sha256: await hacherSource(ev.data) };
  } catch (e) {
    reponse = { erreur: e instanceof Error ? e.message : String(e) };
  }
  self.postMessage(reponse);
};
