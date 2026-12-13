"""Tests de l'extraction des segments (preparation/extraction.py), sur la base EDF synthétique."""

from __future__ import annotations

from pathlib import Path

import mne
import numpy as np
import pandas as pd
import pytest
from scipy.signal import resample_poly

from preparation.config import lire_config
from preparation.entrees import (
    VOIES_CANONIQUES,
    VOIES_EDF,
    construire_candidats,
    lire_tables,
)
from preparation.extraction import (
    ecrire_cache,
    extraire_segment,
    extraire_tous,
    facteurs_reechantillonnage,
    lire_cache,
    longueur_commune,
    quantifier,
)


@pytest.fixture(scope="module")
def candidats(base_synthetique):
    cfg = lire_config(Path(base_synthetique["config_local"]))
    return construire_candidats(
        lire_tables(cfg.racine_pipeline, cfg.colonne_validite_fantomes), cfg.dossier_edf
    )


def _un_eligible(candidats, fs: float):
    el = candidats.eligibles
    for row in el.itertuples():
        if candidats.infos_edf[row.eeg].fs == fs:
            return row, candidats.infos_edf[row.eeg]
    pytest.skip(f"aucun candidat éligible à {fs:g} Hz")


def test_facteurs_reechantillonnage():
    assert facteurs_reechantillonnage(512, 256) == (1, 2)
    assert facteurs_reechantillonnage(256, 256) == (1, 1)
    assert facteurs_reechantillonnage(500, 256) == (64, 125)
    assert facteurs_reechantillonnage(1024, 256) == (1, 4)


def test_segment_256_identique_au_signal_brut(candidats):
    row, info = _un_eligible(candidats, 256.0)
    s = extraire_segment(info, row.onset_s, row.fin_s)
    assert s.voies[:8] == list(VOIES_CANONIQUES)
    assert s.donnees.dtype == np.float32
    attendu_n = round((row.fin_s + 45) * 256) - round((row.onset_s - 45) * 256)
    assert s.n_utile == attendu_n == s.donnees.shape[1]
    assert abs(s.n_utile - (90 + row.duree_stim_s) * 256) <= 2
    # Alignement : l'échantillon i_t0 est l'instant de début de la stimulation.
    assert s.i_t0 == round(row.onset_s * 256) - round((row.onset_s - 45) * 256)
    raw = mne.io.read_raw_edf(info.chemin, preload=False, verbose="ERROR")
    i0 = round((row.onset_s - 45) * 256)
    brut = raw.get_data(picks=[info.voies["Fp1"]], start=i0, stop=i0 + s.n_utile)[0] * 1e6
    np.testing.assert_allclose(s.donnees[0], brut - brut.mean(), atol=1e-3)


def test_segment_512_reechantillonne(candidats):
    row, info = _un_eligible(candidats, 512.0)
    s = extraire_segment(info, row.onset_s, row.fin_s)
    assert s.fs == 256.0 and s.fs_origine == 512.0
    assert abs(s.n_utile - (90 + row.duree_stim_s) * 256) <= 2
    assert abs(s.i_t0 - 45 * 256) <= 1
    raw = mne.io.read_raw_edf(info.chemin, preload=False, verbose="ERROR")
    i0 = round((row.onset_s - 45) * 512)
    i1 = round((row.fin_s + 45) * 512)
    brut = raw.get_data(picks=[info.voies["O1"]], start=i0, stop=i1)[0] * 1e6
    attendu = resample_poly(brut, 1, 2)
    np.testing.assert_allclose(
        s.donnees[VOIES_EDF.index("O1")], attendu - attendu.mean(), atol=1e-2
    )


def test_ecg_et_voie_plate(base_synthetique, candidats):
    for e in base_synthetique["eeg"]:
        if e["eeg"] not in candidats.infos_edf or e["voie_manquante"]:
            continue
        el = candidats.eligibles
        lignes = el[el["eeg"] == e["eeg"]]
        if lignes.empty:
            continue
        r = lignes.iloc[0]
        s = extraire_segment(candidats.infos_edf[e["eeg"]], r["onset_s"], r["fin_s"])
        assert ("ECG" in s.voies) == (e["libelle_ecg"] is not None)
        plate = e["voie_plate"]
        attendu = [{"T7": "T3", "T8": "T4"}.get(plate, plate)] if plate else []
        assert s.voies_plates == attendu


def test_hors_enregistrement(candidats):
    row, info = _un_eligible(candidats, 256.0)
    with pytest.raises(ValueError, match="hors de l'enregistrement"):
        extraire_segment(info, 10.0, 12.0)


def test_quantifier():
    rng = np.random.default_rng(0)
    x = rng.normal(0, 50, size=(3, 1000))
    x[2] *= 200  # amplitude qui impose une échelle plus large
    q, ech = quantifier(x, 0.1)
    assert q.dtype == np.int16
    assert ech[0] == ech[1] == 0.1 and ech[2] > 0.1
    assert np.max(np.abs(q[:2] * ech[:2, None] - x[:2])) <= 0.05 + 1e-9
    assert np.max(np.abs(q[2])) == 32767
    np.testing.assert_allclose(q[2] * ech[2], x[2], atol=ech[2] / 2 + 1e-9)


def test_quantifier_borne_float32():
    """0,1 µV stocké en float32 est légèrement > 0,1 : l'échelle ne doit pas bouger."""
    x = np.full((1, 10), np.float32(0.1) * 32767, dtype=np.float32)
    _, ech = quantifier(x, 0.1)
    assert ech[0] == pytest.approx(0.1, rel=1e-6)


def test_longueur_commune():
    assert longueur_commune([3.0, 12.5]) == int(np.ceil(102.5 * 256)) + 2
    assert longueur_commune([0.0]) == 90 * 256 + 2


def test_cache_aller_retour(tmp_path, candidats):
    el = candidats.eligibles.head(4).copy()
    el["segment_id"] = [f"seg{k}" for k in range(len(el))]
    extraits = extraire_tous(el, candidats.infos_edf)
    pres = pd.DataFrame(
        {"store_id": ["s3", "s1", "s2", "s0"], "presentation_id": ["p3", "p1", "p2", "p0"],
         "segment_id": ["seg0", "seg1", "seg2", "seg0"]}
    )  # fmt: skip
    n = longueur_commune(el["duree_stim_s"].tolist())
    chemin = tmp_path / "cache.h5"
    ecrire_cache(chemin, extraits, pres, n)
    lus, pres_lues, n_lu = lire_cache(chemin)
    assert n_lu == n
    assert list(pres_lues["store_id"]) == ["s0", "s1", "s2", "s3"]  # trié : ordre neutre
    for k, s in extraits.items():
        assert lus[k].voies == s.voies and lus[k].i_t0 == s.i_t0
        np.testing.assert_array_equal(lus[k].donnees, s.donnees)
