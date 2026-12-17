"""Chaîne complète sur données synthétiques, pour le test de bout en bout
(web/tests/navigateur/chaine_complete.spec.ts).

Dans un dossier hors du dépôt : base synthétique, préparation, paquets
(``generer_paquet_aveugle``), exports simulés de L1 et de L2 pour la phase 1, avec
des discordances choisies, puis ``discordances.py``. Écrit ``verite_chaine.json``,
qui donne au test le paquet de consensus, son mot de passe, les chemins utiles et
les segments attendus en discordance. La séance de consensus, ``chaine.py`` et
``lever_aveugle.py`` sont ensuite lancés par le test.

Usage : python outils/generer_chaine_complete.py <dossier_hors_depot>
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

from outils import exports_synthetiques as es
from outils import generer_paquet_aveugle as gpa
from preparation.config import dans_le_depot
from suivi import discordances as disc

NOM_VERITE = "verite_chaine.json"
PHASE = 1


def generer(dossier: Path) -> dict:
    dossier = Path(dossier)
    if dans_le_depot(dossier):
        raise SystemExit("le dossier de sortie doit être hors du dépôt")
    gpa.generer(dossier)
    secret = dossier / "secret"
    config = dossier / "config_local.yaml"
    engagements = dossier / "engagements"
    exports = dossier / "exports"
    mdp = dict(
        ligne.split() for ligne in (secret / "mots_de_passe.txt").read_text("ascii").splitlines()
    )
    cle = pd.read_csv(secret / "cle_segments.csv", dtype=str, keep_default_na=False)
    c = cle[(cle["phase"] == str(PHASE)) & (cle["categorie"] != "entrainement")]
    premieres = c[c["doublon_de"] == ""]
    # Discordances sur les premières présentations de quelques segments, dont un
    # segment présenté deux fois ; L2 répond comme L1 à sa seconde présentation.
    avec_doublon = sorted(set(c.loc[c["doublon_de"] != "", "segment_id"]))
    sans = sorted(set(premieres["segment_id"]) - set(avec_doublon))
    discordants = {*sans[:3], avec_doublon[0]}
    a_contredire = set(premieres.loc[premieres["segment_id"].isin(discordants), "presentation_id"])

    for lecteur in ("L1", "L2"):
        nom = f"paquet_{lecteur}_phase{PHASE}.relec"

        def rep(ligne: dict, lecteur: str = lecteur) -> str:
            contredit = lecteur == "L2" and ligne["presentation_id"] in a_contredire
            return "non" if contredit else "oui"

        es.ecrire(
            exports / lecteur,
            es.simuler_lecture(secret / "paquets" / nom, mdp[nom], rep),
        )
    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(sortie):
        code = disc.main(
            [
                str(exports),
                "--phase",
                str(PHASE),
                "--config",
                str(config),
                "--dossier-engagements",
                str(engagements),
            ]
        )
    if code != 0:
        raise SystemExit(f"discordances.py en échec ({code})")
    nom_cons = f"paquet_CONS_phase{PHASE}.relec"
    mdp = dict(
        ligne.split() for ligne in (secret / "mots_de_passe.txt").read_text("ascii").splitlines()
    )
    plan = pd.read_csv(secret / disc.nom_plan_cons(PHASE), dtype=str)
    verite = {
        "phase": PHASE,
        "racine": str(dossier),
        "config": str(config),
        "engagements": str(engagements),
        "exports": str(exports),
        "secret": str(secret),
        "cons": {
            "chemin": str(secret / "paquets" / nom_cons),
            "mot_de_passe": mdp[nom_cons],
            "n": len(plan),
        },
        "discordants": sorted(discordants),
        "segments_plan_cons": sorted(plan["segment_id"]),
    }
    (dossier / NOM_VERITE).write_text(json.dumps(verite, indent=1), encoding="utf-8")
    return verite


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage : generer_chaine_complete.py <dossier_hors_depot>", file=sys.stderr)
        return 2
    generer(Path(args[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
