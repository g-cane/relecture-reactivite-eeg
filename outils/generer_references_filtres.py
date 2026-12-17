"""Sorties de référence de ``scipy.signal.sosfiltfilt`` pour les tests web (§ 9).

Écrit dans un dossier temporaire donné en argument (jamais dans le dépôt) un
signal synthétique et sa version filtrée par scipy pour chaque réglage de
``filtres_sos.json`` (float64 petit-boutiste), plus ``references.json``.

Usage : python outils/generer_references_filtres.py <dossier>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from scipy import signal

from outils import generer_filtres_sos as gfs
from preparation.config import dans_le_depot

N = 6000


def generer(dossier: Path) -> None:
    dossier = Path(dossier)
    if dans_le_depot(dossier):
        raise SystemExit("le dossier de sortie doit être hors du dépôt")
    dossier.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(6)
    t = np.arange(N) / gfs.FS_HZ
    x = (
        30 * rng.standard_normal(N)
        + 40 * np.sin(2 * np.pi * 10 * t)
        + 15 * np.sin(2 * np.pi * 50 * t)
        + 80 * np.sin(2 * np.pi * 0.1 * t)
        + 200
    )
    x.astype("<f8").tofile(dossier / "signal.f64")
    index = {}
    for k, (cle, r) in enumerate(gfs.calculer()["reglages"].items()):
        y = signal.sosfiltfilt(np.array(r["sos"]), x)
        nom = f"ref_{k:02d}.f64"
        y.astype("<f8").tofile(dossier / nom)
        index[cle] = nom
    (dossier / "references.json").write_text(
        json.dumps({"n": N, "references": index}, indent=1), encoding="utf-8"
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage : python outils/generer_references_filtres.py <dossier>")
    generer(Path(sys.argv[1]))
