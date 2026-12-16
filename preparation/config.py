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
    lecture: dict
    dossier_epochs: Path | None = None  # par défaut : <racine_pipeline>/epochs


def dans_le_depot(chemin: Path) -> bool:
    chemin = chemin.resolve()
    return chemin == RACINE_DEPOT or RACINE_DEPOT in chemin.parents


def charger_lecture() -> dict:
    return yaml.safe_load(FICHIER_LECTURE.read_text(encoding="utf-8"))


def fenetre_echantillons(lecture: dict) -> tuple[int, int]:
    """Échantillons transmis avant et après le début de la stimulation : fenêtre affichée
    (relative au début) plus la marge de filtrage, la même pour tous les segments."""
    fs = float(lecture["fs_cible_Hz"])
    marge = float(lecture["marge_filtre_s"])
    avant = int(round((-float(lecture["fenetre_affichee_s"][0]) + marge) * fs))
    apres = int(round((float(lecture["fenetre_affichee_s"][1]) + marge) * fs))
    return avant, apres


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


def _n_par_patient(p2: dict) -> int | str:
    """1 (par défaut, § 4.3) ou "eeg". Tolère "1" et "EEG"."""
    v = p2.get("n_par_patient")
    if v is None:
        return 1
    if not isinstance(v, bool) and (v == 1 or str(v).strip() == "1"):
        return 1
    if isinstance(v, str) and v.strip().lower() == "eeg":
        return "eeg"
    raise ErreurConfig(
        f'phase2.n_par_patient : 1 ou "eeg" attendu '
        f"(valeur lue : {v!r}, de type {type(v).__name__})."
    )


def lire_config(chemin: Path | str) -> Config:
    """Lit et valide la configuration ; signale toutes les erreurs d'un coup."""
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

    erreurs: list[str] = []

    def valider(fonction, *args, **kwargs):
        try:
            return fonction(*args, **kwargs)
        except ErreurConfig as e:
            erreurs.append(str(e))
            return None

    def types_phase2() -> tuple[str, ...]:
        types = tuple(p2.get("types") or ())
        if not types or not set(types) <= {"clap", "pince"} or len(set(types)) != len(types):
            raise ErreurConfig("phase2.types : sous-ensemble non vide de [clap, pince] attendu.")
        return types

    valeurs = {
        "dossier_edf": valider(_chemin, d, "dossier_edf", doit_exister=True),
        "racine_pipeline": valider(_chemin, d, "racine_pipeline", doit_exister=True),
        "dossier_secret": valider(_chemin, d, "dossier_secret", doit_exister=False),
        "p1_ratio": valider(_part, p1, "ratio_fantomes", "phase1", borne_haute=10.0),
        "p1_doublons": valider(_part, p1, "part_doublons", "phase1"),
        "n_par_patient": valider(_n_par_patient, p2),
        "types": valider(types_phase2),
        "p2_ratio": valider(_part, p2, "ratio_fantomes", "phase2", borne_haute=10.0),
        "p2_doublons": valider(_part, p2, "part_doublons", "phase2"),
        "p2_ancres": valider(_part, p2, "part_ancres_phase1", "phase2"),
        "taille_bloc": valider(_entier, d, "taille_bloc", 2),
        "n_entrainement": valider(_entier, d, "n_entrainement", 0),
        "dossier_epochs": (
            valider(_chemin, d, "dossier_epochs", doit_exister=True)
            if d.get("dossier_epochs") is not None
            else None
        ),
    }
    if erreurs:
        raise ErreurConfig(
            f"config_local.yaml : {len(erreurs)} erreur(s)\n"
            + "\n".join(f"  - {e}" for e in erreurs)
        )
    v = valeurs
    return Config(
        dossier_edf=v["dossier_edf"],
        racine_pipeline=v["racine_pipeline"],
        dossier_secret=v["dossier_secret"],
        phase1=ParamsPhase1(ratio_fantomes=v["p1_ratio"], part_doublons=v["p1_doublons"]),
        phase2=ParamsPhase2(
            n_par_patient=v["n_par_patient"],
            types=v["types"],
            ratio_fantomes=v["p2_ratio"],
            part_doublons=v["p2_doublons"],
            part_ancres_phase1=v["p2_ancres"],
        ),
        taille_bloc=v["taille_bloc"],
        n_entrainement=v["n_entrainement"],
        lecture=charger_lecture(),
        dossier_epochs=v["dossier_epochs"],
    )
