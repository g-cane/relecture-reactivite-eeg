// Mots de passe des paquets (CAHIER_DES_CHARGES.md, § 1.4 et § 5).
// 16 symboles d'un alphabet de 32 sans ambiguïté (ni 0, O, 1, l, I), affichés en
// 4 groupes de 4. Saisie insensible à la casse ; espaces et tirets ignorés ;
// le collage est accepté. Même règle que preparation/relec.py.

export const ALPHABET_MDP = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ";
export const LONGUEUR_MDP = 16;

const SEPARATEURS = /[\s\-‐-―]/gu;

/** Forme canonique (16 majuscules), ou null si la saisie n'est pas un mot de passe valide. */
export function normaliserMotDePasse(saisie: string): string | null {
  const s = saisie.replace(SEPARATEURS, "").toUpperCase();
  if (s.length !== LONGUEUR_MDP) return null;
  for (const c of s) {
    if (!ALPHABET_MDP.includes(c)) return null;
  }
  return s;
}
