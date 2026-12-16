// SHA-256 du paquet (§ 6.7), calculé en flux par tranches de 4 Mo : WebCrypto ne
// sait pas hacher en flux, et le paquet (plusieurs centaines de Mo) n'est jamais
// chargé en entier. Le calcul tourne dans un Web Worker ; repli sur le fil principal
// si le worker ne peut pas démarrer.
import { hacherSource } from "./flux";

export { hacherSource, TRANCHE_OCTETS } from "./flux";

export interface MessageWorker {
  sha256?: string;
  erreur?: string;
}

function dansUnWorker(fichier: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    let w: Worker;
    try {
      w = new Worker(new URL("./sha256.worker.ts", import.meta.url), { type: "module" });
    } catch (e) {
      reject(e instanceof Error ? e : new Error(String(e)));
      return;
    }
    w.onmessage = (ev: MessageEvent<MessageWorker>) => {
      w.terminate();
      if (ev.data.sha256) resolve(ev.data.sha256);
      else reject(new Error(ev.data.erreur ?? "échec du calcul"));
    };
    w.onerror = (ev) => {
      ev.preventDefault();
      w.terminate();
      reject(new Error("worker indisponible"));
    };
    w.postMessage(fichier);
  });
}

/** SHA-256 du fichier du paquet : dans un worker, sinon sur le fil principal. */
export async function sha256Paquet(fichier: Blob): Promise<string> {
  try {
    return await dansUnWorker(fichier);
  } catch {
    return hacherSource(fichier);
  }
}
