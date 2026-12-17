"""Tirage de test : paramètres arbitraires, sans rapport avec le protocole.

Partagé par les tests Python et par les outils qui construisent des paquets de test
(``outils/generer_paquet_aveugle.py``), sans dépendre de pytest. Les paramètres du
tirage de l'étude ne sont jamais écrits dans le dépôt (CLAUDE.md, règle 8).
"""

from __future__ import annotations

from pathlib import Path

import yaml

from preparation.config import lire_config
from preparation.tirage import ErreurTirage, tirer

GRAINE_BASE = 20261213  # base synthétique des tests
GRAINE_TEST = 0x5EED_0000_0000_0000_0000_0000_0000_0001  # arbitraire, jamais celle de l'étude
PARAMS_TEST = {
    "phase1": {"ratio_fantomes": 0.2, "part_doublons": 0.12},
    "phase2": {
        "n_par_patient": "eeg",
        "types": ["clap", "pince"],
        "ratio_fantomes": 0.3,
        "part_doublons": 0.2,
        "part_ancres_phase1": 0.2,
    },
    "taille_bloc": 6,
    "n_entrainement": 2,
}


def config_de_test(base: dict, tmp: Path, graine: int | None = GRAINE_TEST) -> Path:
    cfg = yaml.safe_load(Path(base["config_local"]).read_text(encoding="utf-8"))
    cfg.update(PARAMS_TEST)
    cfg["dossier_secret"] = str(tmp / "secret")
    (tmp / "secret").mkdir(exist_ok=True)
    if graine is not None:
        (tmp / "secret" / "graine.txt").write_text(f"{graine:032x}\n", encoding="ascii")
    chemin = tmp / "config_local.yaml"
    chemin.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return chemin


def graine_faisable(chemin_config: Path) -> int:
    """Première graine de test (déterministe) dont le tirage est réalisable sur la
    petite base synthétique."""
    from preparation.entrees import construire_candidats, lire_tables

    cfg = lire_config(chemin_config)
    el = construire_candidats(lire_tables(cfg.racine_pipeline), cfg.dossier_edf).eligibles
    for k in range(40):
        try:
            tirer(el, cfg, GRAINE_TEST + k)
            return GRAINE_TEST + k
        except ErreurTirage:
            continue
    raise AssertionError("aucune graine de test réalisable")
