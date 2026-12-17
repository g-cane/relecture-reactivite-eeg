// Profil du lecteur (§ 6.1), sans DOM : champs et contrôles. Tout est en texte,
// booléens ou entiers, pour entrer tel quel dans le journal chaîné.

export const CODE_CONSENSUS = "CONS";

export interface ProfilLecteur {
  type: "lecteur";
  code: string;
  initiales: string;
  specialite: string;
  annees_lecture_eeg: number;
  eeg_reanimation_par_mois: number;
  diu_eeg: boolean;
}

/** Séance de consensus : les deux relecteurs sont ensemble devant le même écran (§ 6.6). */
export interface ProfilConsensus {
  type: "consensus";
  code: string;
  initiales_l1: string;
  initiales_l2: string;
}

export type Profil = ProfilLecteur | ProfilConsensus;

export type Saisie = Record<string, string>;

const INITIALES = /^\p{L}{2,4}$/u;

function initiales(v: string | undefined, nom: string): string {
  const t = (v ?? "").replace(/[\s.\-]/g, "").toUpperCase();
  if (!INITIALES.test(t)) throw new Error(`${nom} : 2 à 4 lettres.`);
  return t;
}

function entier(v: string | undefined, nom: string, max: number): number {
  const t = (v ?? "").trim();
  if (!/^\d+$/.test(t) || Number(t) > max) throw new Error(`${nom} : nombre entier entre 0 et ${max}.`);
  return Number(t);
}

/** Profil validé à partir de la saisie du formulaire ; lève une erreur au message lisible. */
export function validerProfil(code: string, s: Saisie): Profil {
  if (code === CODE_CONSENSUS) {
    const l1 = initiales(s.initiales_l1, "Initiales de L1");
    const l2 = initiales(s.initiales_l2, "Initiales de L2");
    if (l1 === l2) throw new Error("Les initiales des deux relecteurs doivent différer.");
    return { type: "consensus", code, initiales_l1: l1, initiales_l2: l2 };
  }
  const specialite = (s.specialite ?? "").trim().replace(/\s+/g, " ");
  if (!specialite || specialite.length > 80) throw new Error("Spécialité : à renseigner (80 caractères au plus).");
  if (s.diu_eeg !== "oui" && s.diu_eeg !== "non") throw new Error("DIU d'EEG : répondez oui ou non.");
  return {
    type: "lecteur",
    code,
    initiales: initiales(s.initiales, "Initiales"),
    specialite,
    annees_lecture_eeg: entier(s.annees_lecture_eeg, "Années de lecture d'EEG", 60),
    eeg_reanimation_par_mois: entier(s.eeg_reanimation_par_mois, "EEG de réanimation lus par mois", 1000),
    diu_eeg: s.diu_eeg === "oui",
  };
}

/** Vrai si un profil enregistré convient à ce code de lecteur. */
export function profilValable(p: unknown, code: string): p is Profil {
  if (!p || typeof p !== "object") return false;
  const x = p as Profil;
  return x.code === code && x.type === (code === CODE_CONSENSUS ? "consensus" : "lecteur");
}
