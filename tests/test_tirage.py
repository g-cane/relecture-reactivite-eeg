"""Tests du tirage (preparation/tirage.py), sur des candidats synthétiques sans EDF.

Les paramètres du tirage sont tirés au hasard : aucune valeur du protocole ici.
"""

from __future__ import annotations

import copy
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from preparation.config import Config, ParamsPhase1, ParamsPhase2, charger_lecture
from preparation.tirage import (
    ALPHABET_ID,
    LONGUEUR_ID,
    ErreurTirage,
    Fenetres,
    arrondi,
    arrondi_controle,
    arrondi_systematique,
    controler,
    identifiants,
    ordonner,
    tertiles,
    tirer,
    tirer_fantomes,
)
from tests.candidats_synthetiques import fabriquer_candidats

LECTURE = charger_lecture()


def config_aleatoire(graine: int) -> Config:
    """Paramètres arbitraires, dans des plages où le tirage est faisable."""
    r = np.random.default_rng(graine)
    p = Path("/nulle/part")
    return Config(
        dossier_edf=p,
        racine_pipeline=p,
        dossier_secret=p,
        phase1=ParamsPhase1(float(r.uniform(0.2, 0.45)), float(r.uniform(0.05, 0.2))),
        phase2=ParamsPhase2(
            n_par_patient="eeg" if r.random() < 0.5 else 1,
            types=("clap", "pince"),
            ratio_fantomes=float(r.uniform(0.2, 0.45)),
            part_doublons=float(r.uniform(0.05, 0.2)),
            part_ancres_phase1=float(r.uniform(0.05, 0.2)),
        ),
        taille_bloc=int(r.integers(6, 13)),
        n_entrainement=int(r.integers(0, 5)),
        colonne_validite_fantomes=None,
        lecture=LECTURE,
    )


@pytest.fixture(scope="module")
def candidats() -> pd.DataFrame:
    return fabriquer_candidats(0)


@pytest.fixture(scope="module")
def tirage_ref(candidats):
    cfg = config_aleatoire(7)
    return tirer(candidats, cfg, graine=2**100 + 12345), cfg


# --------------------------------------------------------------------------
# Briques


def test_arrondi_demi_vers_le_haut():
    assert [arrondi(x) for x in (0.5, 1.5, 2.5, 2.49, 3.51)] == [1, 2, 3, 2, 4]


def test_arrondi_systematique():
    rng = np.random.default_rng(0)
    for _ in range(200):
        a = rng.dirichlet(np.ones(int(rng.integers(1, 8)))) * int(rng.integers(1, 40))
        r = arrondi_systematique(a, rng)
        assert r.sum() == round(a.sum())
        assert np.all((r == np.floor(a + 1e-9)) | (r == np.ceil(a - 1e-9)))


def test_arrondi_controle():
    rng = np.random.default_rng(1)
    for _ in range(200):
        n_l, n_c = int(rng.integers(1, 6)), int(rng.integers(1, 12))
        tailles_c = rng.integers(3, 10, size=n_c)
        parts = rng.dirichlet(np.ones(n_l))
        # Effectifs de lignes entiers, cibles proportionnelles aux tailles de colonnes.
        lignes = arrondi_systematique(parts * tailles_c.sum(), rng)
        cibles = np.outer(lignes / lignes.sum(), tailles_c)
        r = arrondi_controle(cibles, lignes, tailles_c, rng)
        assert np.array_equal(r.sum(axis=1), lignes)
        assert np.array_equal(r.sum(axis=0), tailles_c)
        assert np.all(np.abs(r - cibles) < 1)


def test_tertiles():
    rng = np.random.default_rng(2)
    q = pd.Series(list(rng.random(30)) + [np.nan] * 4)
    t = tertiles(q, rng)
    assert Counter(t) == {1: 10, 2: 10, 3: 10, 0: 4}
    connus = q.notna()
    assert q[connus & (t == 1)].max() < q[connus & (t == 2)].min()
    assert q[connus & (t == 2)].max() < q[connus & (t == 3)].min()


def test_fenetres():
    """Fenêtres affichées [début − 40 s ; fin + 40 s] : deux stimulations dont
    les fenêtres se chevauchent se recouvrent."""
    from types import SimpleNamespace as L

    f = Fenetres()
    f.ajouter_ligne(L(eeg="e", onset_s=100.0, fin_s=110.0))
    assert f.recouvre_ligne(L(eeg="e", onset_s=185.0, fin_s=190.0))  # 145 < 150
    assert not f.recouvre_ligne(L(eeg="e", onset_s=200.0, fin_s=205.0))
    assert not f.recouvre_ligne(L(eeg="autre", onset_s=100.0, fin_s=110.0))
    g = f.copie()
    g.ajouter("e", 1000.0, 1100.0)
    assert not f.recouvre("e", 1050.0, 1060.0) and g.recouvre("e", 1050.0, 1060.0)


def test_identifiants():
    ids = identifiants(5000, np.random.default_rng(3))
    assert len(set(ids)) == 5000
    assert all(len(i) == LONGUEUR_ID and set(i) <= set(ALPHABET_ID) for i in ids)
    # Aucun caractère ambigu ni majuscule (donc jamais un code patient).
    assert not set("".join(ids)) & set("lo01ABCDEFGHIJKLMNOPQRSTUVWXYZ")


def test_ordonner_respecte_l_ecart():
    rng = np.random.default_rng(4)
    for _ in range(30):
        n_eeg, n = int(rng.integers(8, 20)), int(rng.integers(30, 80))
        eegs = [f"e{int(k)}" for k in rng.integers(0, n_eeg, size=n)]
        tailles = np.full(n // 8, 8)
        tailles[: n - tailles.sum()] += 1
        idx = rng.permutation(n)
        blocs = np.split(idx, np.cumsum(tailles)[:-1])
        try:
            seq = ordonner([list(b) for b in blocs], eegs, 5, rng)
        except ErreurTirage:
            continue
        assert sorted(seq) == list(range(n))
        pos = {i: k for k, i in enumerate(seq)}
        for b in range(1, len(blocs)):
            assert max(pos[i] for i in blocs[b - 1]) < min(pos[i] for i in blocs[b])
        dernier = {}
        for k, i in enumerate(seq):
            assert k - dernier.get(eegs[i], -99) >= 5
            dernier[eegs[i]] = k


def test_tirer_fantomes_tolerance(candidats):
    """Fantômes demandés : la part de voisin_affiche suit celle de la référence."""
    appels = candidats[candidats["categorie"] == "appel"]
    occ = Fenetres()
    for row in appels.itertuples():
        occ.ajouter_ligne(row)
    rng = np.random.default_rng(5)
    res = tirer_fantomes(candidats, appels, 100, occ, set(), rng, 5.0)
    assert len(res.indices) == 100
    assert abs(res.part_voisin_fantomes - res.part_voisin_reference) * 100 <= 5.0
    choisis = candidats.loc[res.indices]
    assert (choisis["categorie"] == "fantome").all()
    for row in choisis.itertuples():
        assert not occ.recouvre_ligne(row)


def test_tirer_fantomes_trop_nombreux(candidats):
    appels = candidats[candidats["categorie"] == "appel"]
    with pytest.raises(ErreurTirage, match="pas assez"):
        tirer_fantomes(candidats, appels, 100000, Fenetres(), set(), np.random.default_rng(0), 5)


# --------------------------------------------------------------------------
# Tirage complet


def test_tirage_conforme(tirage_ref, candidats):
    t, cfg = tirage_ref
    assert controler(t, cfg, candidats) == []


@pytest.mark.parametrize("graine_cfg", range(6))
def test_tirage_conforme_configurations_variees(graine_cfg):
    """Configurations arbitraires sur deux bases de candidats riches en fantômes voisins."""
    cands = fabriquer_candidats(0) if graine_cfg % 2 else fabriquer_candidats(105, n_patients=45)
    cfg = config_aleatoire(1000 + graine_cfg)
    t = tirer(cands, cfg, graine=int(np.random.default_rng(graine_cfg).integers(2**62)))
    assert controler(t, cfg, cands) == []


def test_appariement_impossible_signale():
    """Trop peu de fantômes voisins compatibles : erreur explicite, pas de tirage dégradé."""
    cands = fabriquer_candidats(100, n_patients=20)
    cfg = config_aleatoire(0)
    cfg = Config(**{**cfg.__dict__, "phase1": ParamsPhase1(1.0, 0.1)})
    with pytest.raises(ErreurTirage, match="appariement sur voisin_affiche impossible"):
        tirer(cands, cfg, graine=1)


def test_determinisme(candidats, tirage_ref):
    t, cfg = tirage_ref
    t2 = tirer(candidats, cfg, graine=2**100 + 12345)
    pd.testing.assert_frame_equal(t.cle, t2.cle)
    for k in t.plans:
        pd.testing.assert_frame_equal(t.plans[k], t2.plans[k])


def test_graines_differentes(candidats, tirage_ref):
    t, cfg = tirage_ref
    t2 = tirer(candidats, cfg, graine=2**100 + 12346)
    assert set(t.cle["presentation_id"]).isdisjoint(t2.cle["presentation_id"])
    assert list(t.cle["eeg"]) != list(t2.cle["eeg"])


def test_tous_les_appels_en_phase1(tirage_ref, candidats):
    t, _ = tirage_ref
    p1 = t.cle[(t.cle["phase"] == 1) & (t.cle["categorie"] == "appel")]
    appels = candidats[candidats["categorie"] == "appel"]
    assert set(zip(p1["eeg"], p1["onset_s"], strict=True)) == set(
        zip(appels["eeg"], appels["onset_s"], strict=True)
    )


def test_identifiants_sans_information(tirage_ref):
    """Les identifiants ne trahissent ni l'ordre de lecture ni la catégorie."""
    t, _ = tirage_ref
    cle = t.cle
    assert not cle["presentation_id"].duplicated().any()
    assert not cle["store_id"].duplicated().any()
    rang_id = cle["presentation_id"].rank()
    for lecteur in ("rang_L1", "rang_L2"):
        for _, g in cle.groupby("phase"):
            rho = np.corrcoef(rang_id[g.index], g[lecteur])[0, 1]
            assert abs(rho) < 0.25
    # Premier caractère : même loi chez les fantômes et chez les vrais segments.
    f = cle["categorie"] == "fantome"
    for ids in (cle.loc[f, "store_id"], cle.loc[~f, "store_id"]):
        assert set(ids.str[0]) <= set(ALPHABET_ID)


def test_memes_blocs_ordres_differents(tirage_ref):
    t, _ = tirage_ref
    for phase in (1, 2):
        p1, p2 = t.plans[("L1", phase)], t.plans[("L2", phase)]
        b1 = p1.groupby("bloc")["presentation_id"].apply(frozenset)
        b2 = p2.groupby("bloc")["presentation_id"].apply(frozenset)
        assert b1.equals(b2)
        assert list(p1["presentation_id"]) != list(p2["presentation_id"])
        assert list(p1["rang"]) == list(range(1, len(p1) + 1))


def test_doublons_et_ancres(tirage_ref):
    t, cfg = tirage_ref
    cle = t.cle.set_index("presentation_id")
    doublons = cle[(cle["doublon_de"] != "") & ~cle["ancre_phase1"]]
    assert len(doublons) > 0
    for pid, row in doublons.iterrows():
        orig = cle.loc[row["doublon_de"]]
        assert orig["segment_id"] == row["segment_id"] and orig["phase"] == row["phase"]
        assert row["bloc"] - orig["bloc"] >= cfg.lecture["ecart_min_doublon_blocs"]
        assert pid != row["doublon_de"]
    ancres = cle[cle["ancre_phase1"]]
    assert (ancres["phase"] == 2).all() and len(ancres) > 0
    for _, row in ancres.iterrows():
        orig = cle.loc[row["doublon_de"]]
        assert orig["phase"] == 1 and orig["segment_id"] == row["segment_id"]


def test_entrainement_en_tete(tirage_ref):
    t, cfg = tirage_ref
    ent = t.cle[t.cle["categorie"] == "entrainement"]
    assert len(ent) == cfg.n_entrainement
    assert set(ent["type_entrainement"]) <= {"clap", "pince", "fantome"}
    for lecteur in ("L1", "L2"):
        plan = t.plans[(lecteur, 1)]
        assert plan["entrainement"].iloc[: len(ent)].all()
        assert not plan["entrainement"].iloc[len(ent) :].any()


@pytest.mark.parametrize("anomalie", ["identifiant", "rang", "bloc"])
def test_controler_detecte_une_anomalie(tirage_ref, candidats, anomalie):
    t, cfg = tirage_ref
    t2 = copy.deepcopy(t)
    cle = t2.cle
    if anomalie == "identifiant":
        i = cle.index[cle["categorie"] == "fantome"][0]
        cle.loc[i, "presentation_id"] = "ABC"
    elif anomalie == "rang":
        cle.loc[cle["rang_L1"] == 5, "rang_L1"] = 4
    else:
        d = cle.index[(cle["doublon_de"] != "") & ~cle["ancre_phase1"]][0]
        cle.loc[d, "bloc"] = 1
    assert controler(t2, cfg, candidats)
