"""Fixtures communes. Toutes les données sont synthétiques, générées à la volée
dans des dossiers temporaires, jamais dans le dépôt."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from outils.tirage_de_test import GRAINE_BASE
from preparation.generer_base_synthetique import generer


@pytest.fixture(scope="session")
def base_synthetique(tmp_path_factory) -> dict:
    """Base complète (12 EEG de 20 min), générée une fois par session de tests."""
    dossier = tmp_path_factory.mktemp("base") / "synthetique"
    generer(dossier, graine=GRAINE_BASE)
    manifeste = json.loads((dossier / "verite_synthetique.json").read_text(encoding="utf-8"))
    manifeste["dossier"] = str(dossier)
    return manifeste


@pytest.fixture
def dossier_base(base_synthetique) -> Path:
    return Path(base_synthetique["dossier"])
