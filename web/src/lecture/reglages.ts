// Réglages de lecture qui suivent le lecteur d'un segment à l'autre (§ 6.3).
import type { ReglageFiltres } from "../signal/filtres";
import { type DureePage, estDureePage, PAGE_DEFAUT_S } from "./geometrie";

export interface Reglages {
  pageS: DureePage;
  uvParMmEeg: number;
  uvParMmEcg: number;
  filtres: ReglageFiltres;
}

export interface ConfigLecture {
  fenetre_affichee_s: [number, number];
  page_s: { defaut: number; alternatives: number[] };
  sensibilite_uV_par_mm: { defaut: number; paliers: number[]; ecg_defaut: number };
  filtres: { passe_haut_Hz: number; passe_bas_Hz: number; coupe_bande_Hz: number | null };
  /** Largeur physique minimale du tracé (mm) sous laquelle un bandeau avertit ; absente des anciens paquets. */
  largeur_trace_min_mm?: number;
}

export function lireConfigLecture(c: Record<string, unknown>): ConfigLecture {
  const cl = c as unknown as ConfigLecture;
  const f = cl.fenetre_affichee_s;
  if (
    !Array.isArray(f) ||
    f.length !== 2 ||
    !cl.page_s ||
    !Array.isArray(cl.sensibilite_uV_par_mm?.paliers) ||
    !cl.filtres
  ) {
    throw new Error("réglages de lecture incomplets dans le paquet");
  }
  // Les sensibilités sont journalisées telles quelles : entiers seulement.
  const s = cl.sensibilite_uV_par_mm;
  if (![...s.paliers, s.defaut, s.ecg_defaut].every((v) => Number.isSafeInteger(v) && v > 0)) {
    throw new Error("sensibilités non entières dans le paquet");
  }
  return cl;
}

export function reglagesInitiaux(c: ConfigLecture): Reglages {
  return {
    pageS: estDureePage(c.page_s.defaut) ? c.page_s.defaut : PAGE_DEFAUT_S,
    uvParMmEeg: c.sensibilite_uV_par_mm.defaut,
    uvParMmEcg: c.sensibilite_uV_par_mm.ecg_defaut,
    filtres: {
      passeHautHz: c.filtres.passe_haut_Hz,
      passeBasHz: c.filtres.passe_bas_Hz,
      coupeBande: Boolean(c.filtres.coupe_bande_Hz),
    },
  };
}
