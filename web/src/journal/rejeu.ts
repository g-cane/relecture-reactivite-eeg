// Reconstruction des réponses à partir du seul journal (§ 6.7) : la dernière
// validation de chaque rang, sauf si une réouverture l'a suivie. Même règle dans
// suivi/chaine.py.
import type { ReponseEnregistree } from "../session/session";
import type { Entree } from "./chaine";

export function rejouer(entrees: readonly Entree[]): ReponseEnregistree[] {
  const r = new Map<number, ReponseEnregistree>();
  for (const e of entrees) {
    if (e.type === "validation") {
      const rep = e.details.reponse as ReponseEnregistree;
      r.set(rep.rang, rep);
    } else if (e.type === "reouverture") {
      r.delete(e.details.rang as number);
    }
  }
  return [...r.values()].sort((a, b) => a.rang - b.rang);
}
