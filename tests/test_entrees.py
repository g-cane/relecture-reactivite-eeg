"""Tests de la lecture des sorties du pipeline et de l'éligibilité (preparation/entrees.py)."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from preparation.config import lire_config
from preparation.entrees import (
    CLASSES_STIMULATION,
    FICHIERS,
    MARGE_TOTALE_S,
    ErreurEntrees,
    calculer_voisins,
    chemin_table,
    cle_eeg,
    construire_candidats,
    correspondance_voies,
    est_ecg,
    lire_tables,
    nom_electrode,
    normaliser_classe,
    onset_ms,
)

# --------------------------------------------------------------------------
# Normalisations


@pytest.mark.parametrize(
    ("libelle", "attendu"),
    [
        ("EEG Fp1-REF", "Fp1"),
        ("FP2", "Fp2"),
        ("T3-A1A2", "T7"),
        ("EEG T4-Ref", "T8"),
        ("POL C3", "C3"),
        ("t7", "T7"),
        ("O2 - Ref", "O2"),
        ("Cz", None),
        ("ECG", None),
        ("EEG Fpz-REF", None),
    ],
)
def test_nom_electrode(libelle, attendu):
    assert nom_electrode(libelle) == attendu


@pytest.mark.parametrize("libelle", ["ECG", "EKG", "POL ECG", "ECG1-ECG2", "ekg"])
def test_est_ecg(libelle):
    assert est_ecg(libelle)
    assert not est_ecg("EEG C3-REF")


def test_correspondance_voies():
    libelles = ["EEG Fp1-REF", "EEG Fp2-REF", "T3", "C3", "C4", "T4", "O1", "Cz", "EKG"]
    voies, ecg, manquantes, _ = correspondance_voies(libelles)
    assert voies["T7"] == "T3" and voies["T8"] == "T4"
    assert ecg == "EKG"
    assert manquantes == ["O2"]


def test_correspondance_voies_doublon_refuse():
    """T3 et T7 dans le même EDF : ambiguïté, refus."""
    with pytest.raises(ErreurEntrees, match="deux fois"):
        correspondance_voies(["T3", "T7"])


def test_cle_eeg():
    assert cle_eeg("dossier/sous\\enreg_01.EDF") == "enreg_01"
    assert cle_eeg("  enreg_01.edf ") == "enreg_01"
    assert cle_eeg("enreg_01") == "enreg_01"


def test_onset_ms_resiste_au_bruit_flottant():
    for x in (12.345, 1199.999, 0.001, 3600.0):
        for bruit in (-1e-7, 0.0, 1e-7, 3e-7):
            assert onset_ms(x + bruit) == onset_ms(x)


def test_normaliser_classe():
    assert normaliser_classe(" Ignorée ") == "ignoree"
    assert normaliser_classe("ignore") == "ignoree"
    assert normaliser_classe("APPEL") == "appel"


# --------------------------------------------------------------------------
# Base synthétique complète


@pytest.fixture(scope="module")
def candidats(base_synthetique):
    cfg = lire_config(Path(base_synthetique["config_local"]))
    tables = lire_tables(cfg.racine_pipeline, cfg.colonne_validite_fantomes)
    return construire_candidats(tables, cfg.dossier_edf)


def _attendus(verite: dict) -> pd.DataFrame:
    """Candidats attendus, recalculés à partir de la vérité du générateur."""
    lignes = []
    for e in verite["eeg"]:
        for ev in e["evenements"]:
            if ev["analyse"] and ev["classe"] in ("appel", "clap", "pince"):
                lignes.append((e, ev, ev["classe"]))
        for ev in e["fantomes"]:
            if ev["fenetre_valide"]:
                lignes.append((e, ev, "fantome"))
    out = []
    for e, ev, cat in lignes:
        debut, fin = ev["onset_s"], ev["onset_s"] + ev["duree_s"]
        if not e["inclus"]:
            motif = "EEG non inclus"
        elif e["voie_manquante"]:
            motif = "voies manquantes"
        elif debut - MARGE_TOTALE_S < 0 or fin + MARGE_TOTALE_S > e["duree_s"]:
            motif = "bord de l'enregistrement"
        else:
            motif = ""
        out.append(
            {
                "eeg": e["eeg"],
                "onset_ms": onset_ms(debut),
                "categorie": cat,
                "duree": ev["duree_s"],
                "motif": motif,
            }
        )
    return pd.DataFrame(out)


def test_candidats_conformes_a_la_verite(base_synthetique, candidats):
    att = _attendus(base_synthetique).set_index(["eeg", "onset_ms", "categorie"]).sort_index()
    obt = candidats.table.set_index(["eeg", "onset_ms", "categorie"]).sort_index()
    assert list(obt.index) == list(att.index)
    np.testing.assert_allclose(obt["duree_stim_s"], att["duree"], atol=1e-6)
    assert list(obt["motif_exclusion"]) == list(att["motif"])


def test_motifs_exclusion_presents(candidats):
    motifs = set(candidats.table["motif_exclusion"])
    assert {"", "EEG non inclus", "voies manquantes", "bord de l'enregistrement"} <= motifs
    assert candidats.eligibles["eligible"].all()


def test_fantomes_invalides_ecartes(base_synthetique, candidats):
    invalides = {
        (e["eeg"], onset_ms(f["onset_s"]))
        for e in base_synthetique["eeg"]
        for f in e["fantomes"]
        if not f["fenetre_valide"]
    }
    assert invalides
    presents = set(zip(candidats.table["eeg"], candidats.table["onset_ms"], strict=True))
    assert not (invalides & presents)
    assert candidats.colonne_validite == "fenetre_valide"


def test_infos_edf(base_synthetique, candidats):
    for e in base_synthetique["eeg"]:
        if not e["inclus"]:
            assert e["eeg"] not in candidats.infos_edf
            continue
        info = candidats.infos_edf[e["eeg"]]
        assert info.fs == e["fs"]
        assert info.duree_s == pytest.approx(e["duree_s"])
        assert info.ecg == e["libelle_ecg"]
        assert info.manquantes == ([e["voie_manquante"]] if e["voie_manquante"] else [])


def test_voisins_compares_a_un_calcul_brut(base_synthetique, candidats):
    """voisin_s = distance minimale entre intervalles, à toute autre annotation
    de stimulation (y compris non analysée) du même EEG."""
    annot = {
        e["eeg"]: [
            (ev["onset_s"], ev["onset_s"] + ev["duree_s"])
            for ev in e["evenements"]
            if ev["classe"] in CLASSES_STIMULATION
        ]
        for e in base_synthetique["eeg"]
    }
    t = candidats.table
    for eeg, cat, debut, fin, vs, va in zip(
        t["eeg"], t["categorie"], t["onset_s"], t["fin_s"], t["voisin_s"], t["voisin_affiche"],
        strict=True,
    ):  # fmt: skip
        autres = [
            (a, b)
            for a, b in annot[eeg]
            if cat == "fantome" or not (debut - 0.0015 <= a <= fin + 0.0015)
        ]
        if not autres:
            assert np.isnan(vs) and not va
            continue
        d = min(max(0.0, a - fin, debut - b) for a, b in autres)
        assert vs == pytest.approx(d, abs=2e-3)
        assert va == (d <= 40.0)


def test_voisins_cas_simple():
    inv = pd.DataFrame(
        {"eeg": ["e"] * 3, "onset_s": [100.0, 150.0, 300.0],
         "classe": ["appel", "clap", "autre"], "duree_s": [5.0, 2.0, 1.0]}
    )  # fmt: skip
    cands = pd.DataFrame(
        {"eeg": ["e", "e", "e"], "categorie": ["appel", "fantome", "fantome"],
         "onset_s": [100.0, 200.0, 400.0], "fin_s": [105.0, 205.0, 410.0]}
    )  # fmt: skip
    v = calculer_voisins(cands, inv)
    assert list(v["voisin_s"]) == [45.0, 48.0, 248.0]
    assert list(v["voisin_affiche"]) == [False, False, False]


def test_colonne_manquante_refusee(base_synthetique, tmp_path):
    import shutil

    racine = tmp_path / "pipeline"
    shutil.copytree(base_synthetique["racine_pipeline"], racine)
    chemin = chemin_table(racine, "rangs")
    df = pd.read_csv(chemin).drop(columns=["q"])
    df.to_csv(chemin, index=False)
    with pytest.raises(ErreurEntrees, match="colonnes attendues manquantes : q"):
        lire_tables(racine)


def test_fichier_manquant(tmp_path):
    with pytest.raises(ErreurEntrees, match="fichier manquant"):
        lire_tables(tmp_path)
    assert FICHIERS


def test_inventaire_colonne_duration_s(base_synthetique, tmp_path):
    """Noms réels de l'inventaire : file, onset_s, duration_s, type."""
    racine = tmp_path / "pipeline"
    shutil.copytree(base_synthetique["racine_pipeline"], racine)
    chemin = chemin_table(racine, "inventaire")
    inv = pd.read_csv(chemin)
    attendu = inv["duree_s"].to_numpy()
    inv = inv.rename(columns={"eeg": "file", "duree_s": "duration_s", "classe": "type"})
    inv.to_csv(chemin, index=False)
    t = lire_tables(racine)
    np.testing.assert_allclose(t.inventaire["duree_s"].to_numpy(), attendu)
