"""Tests de la lecture de config_local.yaml (preparation/config.py)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from preparation.config import RACINE_DEPOT, ErreurConfig, lire_config


def _ecrire(tmp_path: Path, d: dict) -> Path:
    p = tmp_path / "config_local.yaml"
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    return p


@pytest.fixture
def config_valide(dossier_base: Path) -> dict:
    return yaml.safe_load((dossier_base / "config_local.yaml").read_text(encoding="utf-8"))


def test_config_synthetique_valide(dossier_base: Path):
    c = lire_config(dossier_base / "config_local.yaml")
    assert c.taille_bloc >= 2 and c.phase2.types == ("clap", "pince")
    assert c.lecture["ecart_min_meme_eeg_positions"] == 5


def test_config_absente(tmp_path: Path):
    with pytest.raises(ErreurConfig, match="introuvable"):
        lire_config(tmp_path / "absent.yaml")


def test_exemple_versionne_refuse_tel_quel(tmp_path: Path):
    """Le modèle versionné ne contient aucune valeur : il doit être refusé."""
    with pytest.raises(ErreurConfig):
        lire_config(RACINE_DEPOT / "config_local.exemple.yaml")


@pytest.mark.parametrize(
    ("chemin", "valeur", "message"),
    [
        (("phase1", "ratio_fantomes"), None, "nombre attendu"),
        (("phase1", "part_doublons"), 1.5, "hors de l'intervalle"),
        (("phase2", "n_par_patient"), 2, "n_par_patient"),
        (("phase2", "types"), ["clap", "autre"], "types"),
        (("taille_bloc",), 1, "taille_bloc"),
        (("n_entrainement",), -1, "n_entrainement"),
        (("taille_bloc",), True, "taille_bloc"),
    ],
)
def test_parametres_invalides(tmp_path, config_valide, chemin, valeur, message):
    d = config_valide
    cible = d
    for k in chemin[:-1]:
        cible = cible[k]
    cible[chemin[-1]] = valeur
    with pytest.raises(ErreurConfig, match=message):
        lire_config(_ecrire(tmp_path, d))


@pytest.mark.parametrize("cle", ["dossier_edf", "racine_pipeline", "dossier_secret"])
def test_chemin_dans_le_depot_refuse(tmp_path, config_valide, cle):
    config_valide[cle] = str(RACINE_DEPOT / "tests")
    with pytest.raises(ErreurConfig, match="dépôt"):
        lire_config(_ecrire(tmp_path, config_valide))


def test_dossier_introuvable(tmp_path, config_valide):
    config_valide["dossier_edf"] = str(tmp_path / "absent")
    with pytest.raises(ErreurConfig, match="introuvable"):
        lire_config(_ecrire(tmp_path, config_valide))
