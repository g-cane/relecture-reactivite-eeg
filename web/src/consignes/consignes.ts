// Consignes aux relecteurs (annexe A du cahier des charges), affichées à la première
// utilisation et validées. Leur empreinte est consignée : on sait quel texte a été lu.
import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex } from "@noble/hashes/utils.js";

export interface Consigne {
  titre: string;
  texte: string;
  sousPoints?: string[];
}

export const TITRE_CONSIGNES = "Consignes aux relecteurs";
/** Version validée avec les relecteurs (titre de l'annexe A). */
export const VALIDATION_CONSIGNES = "Texte validé le 21/12/2026.";

export const CONSIGNES: readonly Consigne[] = [
  {
    titre: "Ce que vous voyez.",
    texte:
      "Chaque segment est centré soit sur une stimulation (appel du prénom, claquement de mains " +
      "ou stimulation nociceptive), soit sur un instant sans stimulation. Vous ne savez ni lequel, " +
      "ni le type. Ne cherchez pas à le deviner : jugez le tracé.",
  },
  {
    titre: "Réactivité",
    texte:
      "(terminologie ACNS 2021) : une modification de l'activité cérébrale de fond après la " +
      "stimulation, en fréquence ou en amplitude, y compris une atténuation. Les artefacts seuls " +
      "(muscle, mouvement, clignement) ne sont pas une réactivité : cochez « Artefact ».",
  },
  {
    titre: "Ce que l'on compare",
    texte:
      ": les 40 s qui précèdent le marqueur et les 40 s qui le suivent. Le marqueur indique le " +
      "début de la stimulation, qui peut durer plusieurs secondes : une réponse peut apparaître " +
      "pendant ou après elle. Parcourez les 80 s du segment avant de répondre. Les montages " +
      "longitudinal et transverse sont sur la même page.",
  },
  {
    titre: "Réglages.",
    texte:
      "Vous pouvez changer la sensibilité, la longueur de page et les filtres ; ces réglages " +
      "restent en place d'un segment à l'autre.",
  },
  {
    titre: "Réponses",
    texte:
      ": oui, non ou ininterprétable (tracé trop artefacté ou de qualité insuffisante pour " +
      "juger). Si le tracé est interprétable mais que vous hésitez, choisissez la réponse la plus " +
      "probable.",
  },
  {
    titre: "Types, si oui",
    texte: "(plusieurs possibles) :",
    sousPoints: [
      "accélération du rythme de base : apparition ou augmentation de rythmes plus rapides, ou " +
        "diminution des ondes lentes, avec ou sans atténuation d'amplitude ;",
      "ralentissement : augmentation des ondes lentes δ–θ ou de leur amplitude (réactivité dite " +
        "paradoxale) ;",
      "SIRPIDs : décharges rythmiques, périodiques ou d'allure critique induites par la stimulation ;",
      "autre : à décrire en quelques mots.",
    ],
  },
  {
    titre: "Artefact",
    texte:
      ": cochez dès qu'un artefact gêne ou accompagne la lecture après la stimulation, quelle que " +
      "soit votre réponse.",
  },
  {
    titre: "Rythme",
    texte:
      ": pas de limite de temps ; comptez 30 à 60 s par segment. Faites une pause entre les blocs, " +
      "et pas plus de 3 blocs par jour de préférence. Envoyez le fichier d'export à la fin de " +
      "chaque bloc.",
  },
  {
    titre: "Indépendance",
    texte:
      ": n'échangez pas sur les segments avec l'autre relecteur avant la séance de consensus, sauf " +
      "sur l'entraînement.",
  },
  {
    titre: "Le mot de passe",
    texte: "ne s'écrit nulle part et ne s'envoie pas par le même canal que le paquet.",
  },
];

/** Texte brut des consignes : titre, mention de validation, puis une ligne par point. */
export function texteConsignes(): string {
  const points = CONSIGNES.map((c) =>
    [`${c.titre} ${c.texte}`, ...(c.sousPoints ?? []).map((x) => `- ${x}`)].join("\n"),
  );
  return [TITRE_CONSIGNES, VALIDATION_CONSIGNES, ...points].join("\n");
}

/** SHA-256 du texte des consignes (consigné quand le lecteur les valide). */
export const EMPREINTE_CONSIGNES = bytesToHex(sha256(new TextEncoder().encode(texteConsignes())));
