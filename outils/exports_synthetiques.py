"""Exports simulés de l'application (§ 6.7), pour tester les scripts du § 7 sans navigateur.

Mêmes champs que ``web/src/journal/export.ts`` et ``web/src/session/session.ts`` ;
chaîne d'empreintes scellée par ``suivi/chaine.py``. Un export par fin de bloc,
cumulatif, comme dans l'application.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from preparation import relec
from suivi.chaine import EMPREINTE_ORIGINE, FORMAT_EXPORT, rejouer, sceller
from suivi.exports import sha256_fichier

DEBUT_MS = 1_797_000_000_000


class Journal:
    def __init__(self, session: str = "s1") -> None:
        self.entrees: list[dict[str, Any]] = []
        self.session = session
        self.t = DEBUT_MS

    def ajouter(self, type_: str, details: dict[str, Any]) -> None:
        self.t += 1500
        precedente = self.entrees[-1]["empreinte"] if self.entrees else EMPREINTE_ORIGINE
        self.entrees.append(
            sceller(
                {
                    "n": len(self.entrees),
                    "session": self.session,
                    "horodatage_ms": self.t,
                    "t_mono_ms": self.t - DEBUT_MS,
                    "type": type_,
                    "details": details,
                    "empreinte_precedente": precedente,
                }
            )
        )


def reponse(ligne: dict, lecteur: str, phase: int, sha: str, rep: str, t: int) -> dict:
    return {
        "lecteur": lecteur,
        "phase": phase,
        "bloc": ligne["bloc"],
        "rang": ligne["rang"],
        "presentation_id": ligne["presentation_id"],
        "store_id": ligne["store_id"],
        "entrainement": ligne["entrainement"],
        "reponse": rep,
        "type_acceleration": rep == "oui",
        "type_ralentissement": False,
        "type_sirpids": False,
        "type_autre": False,
        "autre_texte": "",
        "artefact": ligne["rang"] % 7 == 0,
        "t_affichage_ms": t - 20_000,
        "t_validation_ms": t,
        "duree_active_ms": 20_000 + 1000 * (ligne["rang"] % 5),
        "n_sessions": 1,
        "n_pages_vues": 3,
        "longueur_page_finale": 10,
        "mm_par_s_final_milliemes": 30000 - 1000 * (ligne["rang"] % 3),
        "sensibilite_finale": 10,
        "filtres_finaux": {"passe_haut_mHz": 500, "passe_bas_mHz": 70_000, "coupe_bande": True},
        "rouverte": False,
        "version_app": "1.0.0",
        "sha256_paquet": sha,
    }


def simuler_lecture(
    chemin_paquet: Path,
    mot_de_passe: str,
    reponse_de: Callable[[dict], str],
    jusqu_au_rang: int | None = None,
    parcourir: Callable[[dict], bool] = lambda ligne: ligne["rang"] % 3 != 0,
) -> list[dict]:
    """Exports cumulatifs (un par fin de bloc, plus un dernier si la lecture s'arrête
    en cours de bloc). ``reponse_de`` reçoit la ligne du plan ; ``parcourir`` dit si
    le lecteur parcourt toute la fenêtre après le marqueur (sinon, une seule page de
    10 s centrée sur le marqueur)."""
    p = relec.ouvrir_paquet(chemin_paquet, mot_de_passe)
    idx = p.index
    lecteur, phase, plan = idx["lecteur"], idx["phase"], idx["plan"]
    sha = sha256_fichier(chemin_paquet)
    j = Journal()
    j.ajouter(
        "ouverture",
        {
            "lecteur": lecteur,
            "id_paquet": idx["id_paquet"],
            "version_app": "1.0.0",
            "commit_app": "0" * 40,
        },
    )
    j.ajouter("empreinte_paquet", {"sha256_paquet": sha, "taille_octets": 1})
    exports: list[dict] = []

    def exporter() -> None:
        exports.append(
            {
                "format": FORMAT_EXPORT,
                "version_app": "1.0.0",
                "commit_app": "0" * 40,
                "exporte_le": f"2026-12-16T10:{len(exports):02d}:00Z",
                "id_paquet": idx["id_paquet"],
                "lecteur": lecteur,
                "phase": phase,
                "sha256_paquet": sha,
                "profil": {"lecteur": lecteur},
                "calibration": {"px_par_mm_milliemes": 3780},
                "reponses": list(rejouer(j.entrees).values()),
                "n_entrees": len(j.entrees),
                "empreinte_tete": j.entrees[-1]["empreinte"],
                "journal": json.loads(json.dumps(j.entrees)),
            }
        )

    fin = len(plan) if jusqu_au_rang is None else jusqu_au_rang
    for i, ligne in enumerate(plan[:fin]):
        j.ajouter(
            "affichage",
            {
                "rang": ligne["rang"],
                "bloc": ligne["bloc"],
                "presentation_id": ligne["presentation_id"],
                "debut_ms": -5000,
                "page_s": 10,
            },
        )
        if parcourir(ligne):
            # Pages de 10 s jusqu'à la fin de la fenêtre.
            for debut in (5000, 15000, 25000, 30000):
                j.ajouter(
                    "navigation",
                    {"rang": ligne["rang"], "action": "page_suivante", "debut_ms": debut},
                )
        r = reponse(ligne, lecteur, phase, sha, reponse_de(ligne), j.t + 1500)
        j.ajouter("validation", {"reponse": r})
        suivante = plan[i + 1] if i + 1 < len(plan) else None
        if suivante is None or suivante["bloc"] != ligne["bloc"]:
            j.ajouter(
                "fin_bloc",
                {
                    "bloc": ligne["bloc"],
                    "entrainement": ligne["entrainement"],
                    "fin_plan": suivante is None,
                },
            )
            exporter()
    if fin < len(plan) and (not exports or exports[-1]["n_entrees"] != len(j.entrees)):
        exporter()
    return exports


def ecrire(dossier: Path, exports: list[dict]) -> list[Path]:
    dossier.mkdir(parents=True, exist_ok=True)
    chemins = []
    for k, x in enumerate(exports):
        c = dossier / f"export_{x['lecteur']}_phase{x['phase']}_bloc{k:02d}_20261216-1000.json"
        c.write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
        chemins.append(c)
    return chemins
