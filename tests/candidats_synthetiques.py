"""Fabrique de tables de candidats synthétiques, sans EDF, pour tester le tirage
à une échelle réaliste (des dizaines de patients, des centaines d'appels).

Les colonnes sont celles que produit ``preparation.entrees.construire_candidats``.
Codes construits à l'exécution, comme dans le générateur de base synthétique.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from preparation.entrees import calculer_voisins

PREFIXE_RC = "R" + "C"
PREFIXE_PT = "P" + "T"


def fabriquer_candidats(
    graine: int = 0,
    n_patients: int = 30,
    eeg_par_patient: tuple[int, int] = (1, 3),
    duree_eeg_s: float = 3600.0,
) -> pd.DataFrame:
    rng = np.random.default_rng(graine)
    lignes, inventaire = [], []
    n_eeg = 0
    for p in range(n_patients):
        pid = f"{PREFIXE_PT}{p + 1}"
        for _ in range(int(rng.integers(eeg_par_patient[0], eeg_par_patient[1] + 1))):
            n_eeg += 1
            eeg = f"{PREFIXE_RC}{n_eeg:03d}_X{int(rng.integers(1, 9999))}"
            t = float(rng.uniform(50, 150))
            types = ["appel"] * int(rng.integers(3, 9)) + ["clap"] * int(rng.integers(0, 3))
            types += ["pince"] * int(rng.integers(0, 3)) + ["mixte"] * int(rng.integers(0, 2))
            rng.shuffle(types)
            for typ in types:
                duree = float(rng.uniform(*{"appel": (2, 8), "clap": (0.5, 3),
                                            "pince": (5, 15), "mixte": (5, 12)}[typ]))  # fmt: skip
                if t + duree + 50 > duree_eeg_s:
                    break
                inventaire.append({"eeg": eeg, "onset_s": round(t, 3), "classe": typ,
                                   "duree_s": round(duree, 3)})  # fmt: skip
                if typ != "mixte":
                    lignes.append({"eeg": eeg, "pid": pid, "categorie": typ, "onset_s": round(t, 3),
                                   "duree_stim_s": round(duree, 3),
                                   "q_IR": float(rng.uniform()) if typ else np.nan})  # fmt: skip
                t += duree + float(rng.uniform(20, 240))
            # Fantômes du pipeline : loin de toute annotation (± 20 s).
            occupe = [(a["onset_s"], a["onset_s"] + a["duree_s"]) for a in inventaire
                      if a["eeg"] == eeg]  # fmt: skip
            n_f = 0
            for _ in range(400):
                if n_f >= 20:
                    break
                d = float(rng.uniform(1, 12))
                o = round(float(rng.uniform(50, duree_eeg_s - 50 - d)), 3)
                if any(o < b + 20 and a < o + d + 20 for a, b in occupe):
                    continue
                occupe.append((o, o + d))
                lignes.append({"eeg": eeg, "pid": pid, "categorie": "fantome", "onset_s": o,
                               "duree_stim_s": round(d, 3), "q_IR": np.nan})  # fmt: skip
                n_f += 1
    c = pd.DataFrame(lignes)
    c["fin_s"] = c["onset_s"] + c["duree_stim_s"]
    c["onset_ms"] = (c["onset_s"] * 1000).round().astype(int)
    c["eligible"] = True
    c["motif_exclusion"] = ""
    c = calculer_voisins(c, pd.DataFrame(inventaire))
    return c.sort_values(["eeg", "onset_ms", "categorie"]).reset_index(drop=True)
