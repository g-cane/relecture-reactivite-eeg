"""Chaîne d'empreintes synthétique pour le test croisé Python ↔ navigateur (§ 9).

Écrit ``chaine_python.json`` dans <dossier> (hors du dépôt) : des objets délicats
avec leur JSON canonique et leur SHA-256 calculés par Python, et un journal scellé
par Python, que les tests de l'application revérifient.

Usage : python outils/generer_chaine_test.py <dossier>
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from preparation.config import dans_le_depot
from suivi import chaine

TEXTES = [
    "",
    "accents : é è à ç ù ô Œ",
    "émoji : \U0001f9e0\u26a1 \U0001f469\U0001f3fd\u200d\u2695\ufe0f",
    'guillemets " et barre \\ et oblique /',
    "contrôles : \u0000 \u0001 \t \n \r \b \f \u001f \u007f",
    "séparateurs     et espace insécable !",
    "日本語 et \u202edroite à gauche\u202c",
]

OBJETS = [
    None,
    True,
    0,
    -1,
    2**53 - 1,
    -(2**53 - 1),
    [],
    {},
    {"b": 1, "a": [1, 2, {"d": None, "c": False}], "a_b": "x", "a1": 3, "a_": 4},
    *TEXTES,
    {"texte": TEXTES, "n": 42},
]


SHA_FICTIF = "f" * 64


def _reponse(rang: int, texte: str, artefact: bool) -> dict:
    return {"rang": rang, "autre_texte": texte, "artefact": artefact, "sha256_paquet": SHA_FICTIF}


def journal() -> list[dict]:
    entrees: list[dict] = []
    precedente = chaine.EMPREINTE_ORIGINE
    contenus = [
        (
            "ouverture",
            {"lecteur": "L1", "id_paquet": "ab12", "version_app": "0.1.0", "commit_app": "inconnu"},
        ),
        ("empreinte_paquet", {"sha256_paquet": SHA_FICTIF}),
        ("navigation", {"action": "page_suivante", "debut_ms": -5000}),
        ("validation", {"reponse": _reponse(1, TEXTES[2], True)}),
        ("reouverture", {"rang": 1}),
        ("validation", {"reponse": _reponse(1, TEXTES[4], False)}),
        ("validation", {"reponse": _reponse(2, TEXTES[6], False)}),
    ]
    for n, (type_, details) in enumerate(contenus):
        e = chaine.sceller(
            {
                "n": n,
                "session": "0123456789abcdef",
                "horodatage_ms": 1_765_000_000_000 + 1000 * n,
                "t_mono_ms": 1234 + 17 * n,
                "type": type_,
                "details": details,
                "empreinte_precedente": precedente,
            }
        )
        precedente = e["empreinte"]
        entrees.append(e)
    return entrees


def generer(dossier: Path) -> dict:
    dossier = Path(dossier)
    if dans_le_depot(dossier):
        raise SystemExit("le dossier de sortie doit être hors du dépôt")
    dossier.mkdir(parents=True, exist_ok=True)
    entrees = journal()
    contenu = {
        "objets": [
            {
                "valeur": o,
                "canonique": chaine.canonique(o).decode("utf-8"),
                "sha256": hashlib.sha256(chaine.canonique(o)).hexdigest(),
            }
            for o in OBJETS
        ],
        "journal": entrees,
        "rejeu": list(chaine.rejouer(entrees).values()),
    }
    (dossier / "chaine_python.json").write_text(
        json.dumps(contenu, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return contenu


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage : python outils/generer_chaine_test.py <dossier>")
    generer(Path(sys.argv[1]))
