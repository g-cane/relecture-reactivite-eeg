#!/usr/bin/env python3
"""Engagement du protocole : ajoute son SHA-256 à engagements/protocole.json.

    python preparation/engager_protocole.py <chemin_du_pdf> --version 1.0

Le PDF reste où il est : le script le lit en flux pour en calculer l'empreinte,
sans le copier, et refuse un chemin situé dans le dépôt. engagements/protocole.json
est une liste en ajout seul d'entrées {version, date, nom_fichier, sha256} : une
entrée existante n'est jamais modifiée ni supprimée, une version déjà engagée est
refusée, et les amendements (1.1, 1.2…) s'ajoutent à la suite. Seules la version
et l'empreinte s'affichent.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):  # lancé comme script : python preparation/engager_protocole.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from outils import verifier_absence_donnees as vad
from preparation.config import RACINE_DEPOT, dans_le_depot

NOM_JSON = "protocole.json"


class Refus(Exception):
    """Engagement refusé ; le message ne recopie ni chemin ni contenu."""


def sha256_flux(chemin: Path) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def _cle_version(v: str) -> tuple[int, int]:
    majeure, mineure = v.split(".")
    return int(majeure), int(mineure)


def _version_commitee(chemin_json: Path) -> bytes | None:
    """Contenu de protocole.json au dernier commit, si le dossier est suivi par git."""
    dossier = chemin_json.parent
    if not dossier.is_dir():
        return None
    try:
        r = subprocess.run(
            ["git", "-C", str(dossier), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            return None
        racine = Path(r.stdout.strip()).resolve()
        relatif = chemin_json.resolve().relative_to(racine).as_posix()
        r = subprocess.run(
            ["git", "-C", str(racine), "cat-file", "blob", f"HEAD:{relatif}"],
            capture_output=True,
        )
    except (OSError, ValueError):
        return None
    return r.stdout if r.returncode == 0 else None


def lire_engagements(chemin_json: Path) -> list[dict]:
    if not chemin_json.exists():
        contenu = None
        entrees: list[dict] = []
    else:
        contenu = chemin_json.read_bytes()
        try:
            entrees = json.loads(contenu.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise Refus(f"{NOM_JSON} est illisible : corrigez-le à partir de git.") from e
        if vad.erreurs_protocole(entrees):
            raise Refus(f"{NOM_JSON} ne respecte pas son schéma : corrigez-le à partir de git.")
    commitee = _version_commitee(chemin_json)
    if commitee is not None and not vad.prolonge(commitee, contenu):
        raise Refus(
            f"{NOM_JSON} : une entrée déjà committée a été modifiée ou supprimée. "
            "Restaurez-la (git checkout) : les engagements sont en ajout seul."
        )
    return entrees


def engager(chemin_pdf: Path, version: str, dossier_engagements: Path) -> dict:
    chemin_pdf = Path(chemin_pdf)
    if dans_le_depot(chemin_pdf):
        raise Refus("le protocole doit rester hors du dépôt : donnez un chemin à l'extérieur.")
    if not chemin_pdf.is_file():
        raise Refus("fichier du protocole introuvable.")
    if not vad.VERSION_PROTOCOLE.fullmatch(version):
        raise Refus("version attendue au format X.Y (1.0, puis 1.1 pour un amendement).")
    nom = chemin_pdf.name
    if not vad.NOM_FICHIER_PROTOCOLE.fullmatch(nom):
        raise Refus(
            "nom de fichier non permis : un .pdf, en lettres ASCII, chiffres, « . », « _ » "
            "ou « - », sans espace ni accent. Renommez le fichier, puis relancez."
        )
    if vad.masquer(nom) != nom:
        raise Refus("nom de fichier non permis : il ressemble à un code patient.")

    chemin_json = Path(dossier_engagements) / NOM_JSON
    entrees = lire_engagements(chemin_json)
    if any(e["version"] == version for e in entrees):
        raise Refus(f"la version {version} est déjà engagée : une entrée ne se modifie pas.")
    if entrees and _cle_version(version) <= max(_cle_version(e["version"]) for e in entrees):
        raise Refus("la version doit suivre la dernière version engagée.")
    sha = sha256_flux(chemin_pdf)
    if any(e["sha256"] == sha for e in entrees):
        raise Refus("ce fichier est déjà engagé sous une autre version.")

    entree = {
        "version": version,
        "date": dt.datetime.now(dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "nom_fichier": nom,
        "sha256": sha,
    }
    texte = json.dumps([*entrees, entree], indent=2, ensure_ascii=False) + "\n"
    if vad.verifier_contenu(f"engagements/{NOM_JSON}", texte.encode("utf-8")):
        raise Refus("l'entrée produite ne passe pas le garde-fou.")
    chemin_json.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin_json.with_name(NOM_JSON + ".tmp")
    provisoire.write_text(texte, encoding="utf-8")
    os.replace(provisoire, chemin_json)
    return entree


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("pdf", type=Path, help="chemin du protocole (PDF), hors du dépôt")
    p.add_argument("--version", required=True, help="version du protocole, au format X.Y")
    p.add_argument(
        "--dossier-engagements",
        type=Path,
        default=RACINE_DEPOT / "engagements",
        help="où compléter protocole.json (par défaut : engagements/ du dépôt)",
    )
    args = p.parse_args(argv)
    try:
        e = engager(args.pdf, args.version, args.dossier_engagements)
    except Refus as err:
        print(f"REFUSÉ : {err}", file=sys.stderr)
        return 1
    print(f"version : {e['version']}")
    print(f"sha256  : {e['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
