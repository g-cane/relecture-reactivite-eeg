"""Coefficients des filtres d'affichage (CAHIER_DES_CHARGES.md, § 6.3).

Calculés une fois, avec scipy, pour 256 Hz et pour chaque réglage proposé, puis
rangés dans ``web/src/signal/filtres_sos.json`` (aucune donnée patient). Le
navigateur applique ces sections du second ordre aller-retour, avec le même
remplissage aux bords que ``scipy.signal.sosfiltfilt`` (prolongement impair de
``padlen`` échantillons, conditions initiales ``sosfilt_zi`` × premier échantillon).

Usage, depuis la racine du dépôt :
    python outils/generer_filtres_sos.py            # réécrit le fichier
    python outils/generer_filtres_sos.py --verifier # code 1 si le fichier n'est pas à jour
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy import signal

RACINE = Path(__file__).resolve().parents[1]
FICHIER = RACINE / "web" / "src" / "signal" / "filtres_sos.json"

FS_HZ = 256
ORDRE = 2
PASSE_HAUT_HZ = (0.16, 0.5, 1, 2)
PASSE_BAS_HZ = (15, 30, 35, 70)
COUPE_BANDE_HZ = 50
Q_COUPE_BANDE = 30


def cle(passe_haut: float, passe_bas: float, coupe_bande: bool) -> str:
    """Clé d'un réglage, identique côté TypeScript (``String(nombre)``)."""
    return f"{passe_haut:g}|{passe_bas:g}|{int(coupe_bande)}"


def sections(passe_haut: float, passe_bas: float, coupe_bande: bool) -> np.ndarray:
    sos = [
        signal.butter(ORDRE, passe_haut, btype="highpass", fs=FS_HZ, output="sos"),
        signal.butter(ORDRE, passe_bas, btype="lowpass", fs=FS_HZ, output="sos"),
    ]
    if coupe_bande:
        b, a = signal.iirnotch(COUPE_BANDE_HZ, Q_COUPE_BANDE, fs=FS_HZ)
        sos.append(signal.tf2sos(b, a))
    return np.vstack(sos)


def padlen(sos: np.ndarray) -> int:
    """Longueur de prolongement par défaut de ``scipy.signal.sosfiltfilt``."""
    ntaps = 2 * len(sos) + 1
    ntaps -= min(int((sos[:, 2] == 0).sum()), int((sos[:, 5] == 0).sum()))
    return 3 * ntaps


def calculer() -> dict:
    reglages = {}
    for ph in PASSE_HAUT_HZ:
        for pb in PASSE_BAS_HZ:
            for cb in (True, False):
                sos = sections(ph, pb, cb)
                reglages[cle(ph, pb, cb)] = {
                    "sos": sos.tolist(),
                    "zi": signal.sosfilt_zi(sos).tolist(),
                    "padlen": padlen(sos),
                }
    return {
        "description": "Butterworth d'ordre 2 et iirnotch, à phase nulle (sosfiltfilt)",
        "fs_Hz": FS_HZ,
        "ordre": ORDRE,
        "passe_haut_Hz": list(PASSE_HAUT_HZ),
        "passe_bas_Hz": list(PASSE_BAS_HZ),
        "coupe_bande_Hz": COUPE_BANDE_HZ,
        "q_coupe_bande": Q_COUPE_BANDE,
        "reglages": reglages,
    }


def texte() -> str:
    return json.dumps(calculer(), indent=1) + "\n"


def identiques(a: object, b: object, tolerance: float = 1e-10) -> bool:
    """Égalité structurelle, à l'arrondi flottant près (scipy varie d'une plateforme à l'autre)."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(identiques(a[k], b[k], tolerance) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(
            identiques(x, y, tolerance) for x, y in zip(a, b, strict=True)
        )
    if isinstance(a, float | int) and isinstance(b, float | int):
        return abs(a - b) <= tolerance * max(1.0, abs(a), abs(b))
    return a == b


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--verifier", action="store_true")
    args = p.parse_args(argv)
    if args.verifier:
        a_jour = FICHIER.is_file() and identiques(
            json.loads(FICHIER.read_text(encoding="utf-8")), calculer()
        )
        print("filtres_sos.json : à jour" if a_jour else "filtres_sos.json : à régénérer")
        return 0 if a_jour else 1
    FICHIER.write_text(texte(), encoding="utf-8")
    print(f"écrit : {FICHIER.relative_to(RACINE)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
