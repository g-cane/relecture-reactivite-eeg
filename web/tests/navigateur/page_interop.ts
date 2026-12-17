// Page de test (hors du build) : ouvre le paquet choisi avec le module de l'application
// et renvoie, pour chaque segment, l'empreinte du signal déchiffré.
import { ErreurPaquet, ouvrirPaquet, type MetaSegment } from "../../src/relec/paquet";

export interface ResultatInterop {
  erreur?: string;
  lecteur?: string;
  phase?: number;
  plan?: unknown[];
  segments?: Record<string, { sha256: string; meta: MetaSegment; longueur: number }>;
}

declare global {
  interface Window {
    interop(motDePasse: string): Promise<ResultatInterop>;
  }
}

function hex(b: ArrayBuffer): string {
  return [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
}

window.interop = async (motDePasse) => {
  const fichier = (document.getElementById("paquet") as HTMLInputElement).files?.[0];
  if (!fichier) return { erreur: "aucun fichier" };
  try {
    const p = await ouvrirPaquet(fichier, motDePasse);
    const segments: NonNullable<ResultatInterop["segments"]> = {};
    for (const sid of Object.keys(p.index.blocs)) {
      const s = await p.lireSegment(sid);
      const octets = new Uint8Array(s.donnees.buffer, s.donnees.byteOffset, s.donnees.byteLength);
      segments[sid] = {
        sha256: hex(await crypto.subtle.digest("SHA-256", octets)),
        meta: s.meta,
        longueur: s.donnees.length,
      };
      s.effacer();
    }
    return { lecteur: p.index.lecteur, phase: p.index.phase, plan: p.index.plan, segments };
  } catch (e) {
    return { erreur: e instanceof ErreurPaquet ? e.code : String(e) };
  }
};
