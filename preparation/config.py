"""Lecture et validation de ``config_local.yaml`` (non versionné).

Les paramètres du tirage viennent du protocole : ils ne sont jamais écrits
dans le dépôt, seulement lus ici.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

RACINE_DEPOT = Path(__file__).resolve().parents[1]
FICHIER_LECTURE = RACINE_DEPOT / "config_lecture.yaml"


class ErreurConfig(ValueError):
    """Configuration absente, incomplète ou dangereuse."""


@dataclass(frozen=True)
class ParamsPhase1:
    ratio_fantomes: float
    part_doublons: float


@dataclass(frozen=True)
class ParamsPhase2:
    n_par_patient: int | str  # 1 ou "eeg"
    types: tuple[str, ...]
    ratio_fantomes: float
    part_doublons: float
    part_ancres_phase1: float


@dataclass(frozen=True)
class Config:
    dossier_edf: Path
    racine_pipeline: Path
    dossier_secret: Path
    phase1: ParamsPhase1
    phase2: ParamsPhase2
    taille_bloc: int
    n_entrainement: int
    colonne_validite_fantomes: str | None
    lecture: dict
    dossier_epochs: Path | None = None  # par défaut : <racine_pipeline>/epochs


def dans_le_depot(chemin: Path) -> bool:
    chemin = chemin.resolve()
    return chemin == RACINE_DEPOT or RACINE_DEPOT in chemin.parents


def charger_lecture() -> dict:
    return yaml.safe_load(FICHIER_LECTURE.read_text(encoding="utf-8"))


def _part(d: dict, cle: str, ou: str, borne_haute: float = 1.0) -> float:
    v = d.get(cle)
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise ErreurConfig(f"{ou}.{cle} : nombre attendu (valeur du protocole).")
    if not 0.0 <= float(v) <= borne_haute:
        raise ErreurConfig(f"{ou}.{cle} : hors de l'intervalle [0 ; {borne_haute}].")
    return float(v)


def _entier(d: dict, cle: str, minimum: int) -> int:
    v = d.get(cle)
    if isinstance(v, bool) or not isinstance(v, int) or v < minimum:
        raise ErreurConfig(f"{cle} : entier ≥ {minimum} attendu (valeur du protocole).")
    return v


def _chemin(d: dict, cle: str, doit_exister: bool) -> Path:
    v = d.get(cle)
    if not isinstance(v, str) or not v.strip():
        raise ErreurConfig(f"{cle} : chemin attendu.")
    p = Path(v).expanduser()
    if dans_le_depot(p):
        raise ErreurConfig(
            f"{cle} : ce chemin est dans le dépôt git. Les données et le dossier secret "
            "doivent rester hors du dépôt."
        )
    if doit_exister and not p.is_dir():
        raise ErreurConfig(f"{cle} : dossier introuvable.")
    return p


def lire_config(chemin: Path | str) -> Config:
    chemin = Path(chemin)
    if not chemin.is_file():
        raise ErreurConfig(
            "config_local.yaml introuvable. Copiez config_local.exemple.yaml et renseignez-le."
        )
    d = yaml.safe_load(chemin.read_text(encoding="utf-8")) or {}
    if not isinstance(d, dict):
        raise ErreurConfig("config_local.yaml : un dictionnaire YAML est attendu.")

    p1 = d.get("phase1") or {}
    p2 = d.get("phase2") or {}
    if not isinstance(p1, dict) or not isinstance(p2, dict):
        raise ErreurConfig("phase1 et phase2 doivent être des dictionnaires.")
    n_par_patient = p2.get("n_par_patient")
    if n_par_patient not in (1, "eeg"):
        raise ErreurConfig('phase2.n_par_patient : 1 ou "eeg" attendu.')
    types = tuple(p2.get("types") or ())
    if not types or not set(types) <= {"clap", "pince"} or len(set(types)) != len(types):
        raise ErreurConfig("phase2.types : sous-ensemble non vide de [clap, pince] attendu.")
    colonne_validite = d.get("colonne_validite_fantomes")
    if colonne_validite is not None and not isinstance(colonne_validite, str):
        raise ErreurConfig("colonne_validite_fantomes : nom de colonne attendu.")

    return Config(
        dossier_edf=_chemin(d, "dossier_edf", doit_exister=True),
        racine_pipeline=_chemin(d, "racine_pipeline", doit_exister=True),
        dossier_secret=_chemin(d, "dossier_secret", doit_exister=False),
        phase1=ParamsPhase1(
            ratio_fantomes=_part(p1, "ratio_fantomes", "phase1", borne_haute=10.0),
            part_doublons=_part(p1, "part_doublons", "phase1"),
        ),
        phase2=ParamsPhase2(
            n_par_patient=n_par_patient,
            types=types,
            ratio_fantomes=_part(p2, "ratio_fantomes", "phase2", borne_haute=10.0),
            part_doublons=_part(p2, "part_doublons", "phase2"),
            part_ancres_phase1=_part(p2, "part_ancres_phase1", "phase2"),
        ),
        taille_bloc=_entier(d, "taille_bloc", 2),
        n_entrainement=_entier(d, "n_entrainement", 0),
        colonne_validite_fantomes=colonne_validite,
        lecture=charger_lecture(),
        dossier_epochs=(
            _chemin(d, "dossier_epochs", doit_exister=True)
            if d.get("dossier_epochs") is not None
            else None
        ),
    )
