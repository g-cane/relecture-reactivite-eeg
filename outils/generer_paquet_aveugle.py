#!/usr/bin/env python3
"""Paquets de test pour le contrôle de l'aveugle (CAHIER_DES_CHARGES.md, § 9).

Par le vrai chemin de préparation, dans un dossier **hors du dépôt** :
base synthétique → ``preparer_segments.py`` → ``construire_paquets.py``. Les paquets
contiennent donc de vrais segments de plusieurs types, des fantômes, des doublons
et des ancres. Paramètres du tirage : les valeurs arbitraires des tests.

Écrit aussi ``verite_aveugle.json`` (dans le même dossier temporaire), qui donne aux
tests la vérité de chaque segment stocké et la liste de ce qui ne doit apparaître
nulle part dans l'application. Rien n'est affiché en console.

Usage : python outils/generer_paquet_aveugle.py <dossier_hors_depot>
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from outils.tirage_de_test import GRAINE_BASE, config_de_test, graine_faisable
from preparation import construire_paquets as cp
from preparation import preparer_segments as ps
from preparation import relec
from preparation.config import dans_le_depot
from preparation.generer_base_synthetique import generer as generer_base

NOM_VERITE = "verite_aveugle.json"
# Colonnes de la clé que l'application connaît légitimement (identifiants publics,
# phase, bloc, et la durée de stimulation, qu'elle dessine) ; toutes les autres sont
# secrètes et ne doivent apparaître nulle part.
COLONNES_PUBLIQUES = frozenset({"presentation_id", "store_id", "phase", "bloc", "duree_stim_s"})
# Catégories dont le libellé ne doit apparaître nulle part (l'entraînement est
# signalé comme tel aux relecteurs, § 6.2).
CATEGORIES_SECRETES = ("appel", "clap", "pince", "fantome")


def generer(dossier: Path) -> dict:
    dossier = Path(dossier)
    if dans_le_depot(dossier):
        raise SystemExit("le dossier de sortie doit être hors du dépôt")
    dossier.mkdir(parents=True, exist_ok=True)
    base = dossier / "base"
    generer_base(base, graine=GRAINE_BASE)
    manifeste = json.loads((base / "verite_synthetique.json").read_text(encoding="utf-8"))
    config = config_de_test(manifeste, dossier, graine=None)
    graine = graine_faisable(config)
    secret = dossier / "secret"
    (secret / "graine.txt").write_text(f"{graine:032x}\n", encoding="ascii")
    engagements = dossier / "engagements"
    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(sortie):
        code_p = ps.main(["--config", str(config), "--dossier-engagements", str(engagements)])
        code_c = cp.main(["--config", str(config), "--dossier-engagements", str(engagements)])
    if code_p != 0 or code_c != 0:
        raise SystemExit(f"préparation ({code_p}) ou construction ({code_c}) en échec")

    cle = pd.read_csv(secret / "cle_segments.csv", keep_default_na=False, dtype=str)
    mots_de_passe = dict(
        ligne.split()
        for ligne in (secret / cp.NOM_MOTS_DE_PASSE).read_text(encoding="ascii").splitlines()
    )
    paquets, segments = [], {}
    for phase in (1, 2):
        for lecteur in ("L1", "L2"):
            nom = cp.nom_paquet(lecteur, phase)
            chemin = secret / "paquets" / nom
            p = relec.ouvrir_paquet(chemin, mots_de_passe[nom])
            paquets.append(
                {
                    "nom": nom,
                    "chemin": str(chemin),
                    "mot_de_passe": mots_de_passe[nom],
                    "lecteur": lecteur,
                    "phase": phase,
                    "id_paquet": p.index["id_paquet"],
                    # store_id de chaque présentation, dans l'ordre de lecture.
                    "plan": [x["store_id"] for x in p.index["plan"]],
                }
            )
            for sid, meta, _ in p.segments():
                segments[sid] = {
                    "duree_stim_s": meta["duree_stim_s"],
                    "ecg_present": meta["ecg_present"],
                }
    for ligne in cle.to_dict("records"):
        s = segments[ligne["store_id"]]
        s["categorie"] = ligne["categorie"]
        s["presentation_id"] = ligne["presentation_id"]
        s["doublon"] = ligne["doublon_de"] != ""
        s["ancre"] = ligne.get("ancre_phase1", "") not in ("", "False", "0")
        s["segment_id"] = ligne.get("segment_id", "")

    secretes = sorted(set(cle.columns) - COLONNES_PUBLIQUES)
    valeurs = set(CATEGORIES_SECRETES)
    # doublon_de renvoie à un presentation_id, public : le secret est le lien, pas la valeur.
    for colonne in ("segment_id", "eeg", "pid"):
        if colonne in cle.columns:
            valeurs |= {v for v in cle[colonne] if v}
    verite = {
        "dossier_secret": str(secret),
        "paquets": paquets,
        "segments": segments,
        "interdits": {"cles": secretes, "valeurs": sorted(valeurs)},
    }
    (dossier / NOM_VERITE).write_text(json.dumps(verite, ensure_ascii=False), encoding="utf-8")
    return verite


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage : generer_paquet_aveugle.py <dossier_hors_depot>", file=sys.stderr)
        return 2
    generer(Path(args[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
