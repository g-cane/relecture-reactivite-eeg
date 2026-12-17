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
    a_electrode,
    calculer_voisins,
    chemin_table,
    cle_eeg,
    construire_candidats,
    controles_appariement,
    correspondance_voies,
    diagnostic_durees,
    est_ecg,
    lire_info_edf,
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


def test_a_electrode():
    assert a_electrode(["EEG Fp1", "EEG Cz-REF", "ECG1+"], "Cz")
    assert a_electrode(["FZ", "C3"], "Fz")
    assert not a_electrode(["EEG Fp1", "EEG C3"], "Cz")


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
    return construire_candidats(lire_tables(cfg.racine_pipeline), cfg.dossier_edf)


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

    def intervalles(e, garder):
        return [
            (ev["onset_s"], ev["onset_s"] + ev["duree_s"])
            for ev in e["evenements"]
            if garder(ev["classe"])
        ]

    annot = {e["eeg"]: intervalles(e, CLASSES_STIMULATION.__contains__)
             for e in base_synthetique["eeg"]}  # fmt: skip
    toutes = {e["eeg"]: intervalles(e, lambda c: c != "ignoree")
              for e in base_synthetique["eeg"]}  # fmt: skip
    t = candidats.table
    n_affichees = 0
    for eeg, cat, debut, fin, vs, va, aa in zip(
        t["eeg"], t["categorie"], t["onset_s"], t["fin_s"], t["voisin_s"], t["voisin_affiche"],
        t["annotation_affichee"], strict=True,
    ):  # fmt: skip

        def hors_episode(liste, cat=cat, debut=debut, fin=fin):
            return [
                (a, b)
                for a, b in liste
                if cat == "fantome" or not (debut - 0.0015 <= a <= fin + 0.0015)
            ]

        dist = [max(0.0, a - fin, debut - b) for a, b in hors_episode(toutes[eeg])]
        assert aa == any(d <= 40.0 for d in dist)
        n_affichees += aa
        autres = hors_episode(annot[eeg])
        if not autres:
            assert np.isnan(vs) and not va
            continue
        d = min(max(0.0, a - fin, debut - b) for a, b in autres)
        assert vs == pytest.approx(d, abs=2e-3)
        assert va == (d <= 40.0)
    assert 0 < n_affichees < len(t)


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
    # annotation_affichee : tout type (« autre » à 300 s est à 95 s du 3e segment).
    assert list(v["annotation_affichee"]) == [False, False, False]


def test_annotation_affichee_tout_type_non_ignore():
    inv = pd.DataFrame(
        {"eeg": ["e"] * 4, "onset_s": [100.0, 230.0, 330.0, 420.0],
         "classe": ["appel", "nan", "autre", "pince"], "duree_s": [5.0, 1.0, 2.0, 1.0],
         "ignoree": [False, False, False, True]}
    )  # fmt: skip
    cands = pd.DataFrame(
        {"eeg": ["e"] * 4, "categorie": ["appel", "fantome", "fantome", "fantome"],
         "onset_s": [100.0, 200.0, 360.0, 400.0], "fin_s": [105.0, 205.0, 365.0, 405.0]}
    )  # fmt: skip
    v = calculer_voisins(cands, inv)
    # appel : sa propre annotation est exclue ; la plus proche (sans type) est à 125 s.
    # fantôme à 200 s : annotation sans type à 25 s ; fantôme à 360 s : « autre » à 28 s ;
    # fantôme à 400 s : seule la pince ignorée est proche, elle ne compte pas.
    assert list(v["annotation_affichee"]) == [False, True, True, False]
    assert list(v["voisin_affiche"]) == [False, False, False, False]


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


def test_annotations_ignorees_jamais_voisines():
    """Traces de relecture (ignoree vrai) : jamais comptées, quel que soit leur type."""
    inv = pd.DataFrame(
        {"eeg": ["e"] * 3, "onset_s": [130.0, 300.0, 500.0], "classe": ["appel", "pince", "autre"],
         "duree_s": [2.0, 2.0, 2.0], "ignoree": [True, False, False]}
    )  # fmt: skip
    cands = pd.DataFrame(
        {"eeg": ["e", "e"], "categorie": ["fantome", "fantome"],
         "onset_s": [100.0, 480.0], "fin_s": [105.0, 485.0]}
    )  # fmt: skip
    v = calculer_voisins(cands, inv)
    assert list(v["voisin_s"]) == [195.0, 178.0]  # l'appel ignoré et « autre » ne comptent pas
    assert not v["voisin_affiche"].any()
    assert list(v["annotation_affichee"]) == [False, True]  # « autre » compte ici


def test_controles_appariement_nuls(base_synthetique):
    cfg = lire_config(Path(base_synthetique["config_local"]))
    controles = controles_appariement(lire_tables(cfg.racine_pipeline))
    assert set(controles.values()) == {0}, controles


def _copie_pipeline(base, tmp_path) -> Path:
    racine = tmp_path / "pipeline"
    shutil.copytree(base["racine_pipeline"], racine)
    return racine


def test_metadonnee_manquante_detectee(base_synthetique, tmp_path):
    racine = _copie_pipeline(base_synthetique, tmp_path)
    chemin = chemin_table(racine, "epochs_appel")
    m = pd.read_excel(chemin)
    retiree = m[m["episode_ok"]].iloc[0]
    m.drop(index=retiree.name).to_excel(chemin, index=False)
    tables = lire_tables(racine)
    c = controles_appariement(tables)
    n_features = tables.rangs["feature"].nunique()
    assert c["rangs : lignes sans métadonnées"] == n_features
    assert c["épisodes : lignes sans métadonnées"] == 1
    t = construire_candidats(tables, Path(base_synthetique["dossier_edf"])).table
    sel = t[(t["categorie"] == "appel") & (t["onset_ms"] == onset_ms(retiree["onset_s"]))]
    assert list(sel["motif_exclusion"]) in (["métadonnées introuvables"], ["EEG non inclus"])


def test_episode_ok_incoherent_detecte(base_synthetique, tmp_path):
    racine = _copie_pipeline(base_synthetique, tmp_path)
    chemin = chemin_table(racine, "epochs_faux")
    m = pd.read_excel(chemin)
    inclus = set(pd.read_csv(chemin_table(racine, "eeg_inclus"))["eeg"])
    k = m.index[m["episode_ok"] & m["file"].str.removesuffix(".edf").isin(inclus)][0]
    m.loc[k, "episode_ok"] = False
    m.to_excel(chemin, index=False)
    tables = lire_tables(racine)
    assert controles_appariement(tables)["épisodes avec episode_ok faux"] == 1
    t = construire_candidats(tables, Path(base_synthetique["dossier_edf"])).table
    assert (t["motif_exclusion"] == "incohérence : episode_ok faux").sum() == 1


# --------------------------------------------------------------------------
# Jointures : clé (fichier, EEG, onset_s au millième), une ligne au plus de chaque côté

TABLES_MELANGEES = ("rangs", "episodes", "epochs_appel", "epochs_clap", "epochs_pince",
                    "epochs_faux")  # fmt: skip


@pytest.mark.parametrize("nom", TABLES_MELANGEES)
def test_jointure_insensible_a_l_ordre_des_lignes(base_synthetique, candidats, tmp_path, nom):
    racine = _copie_pipeline(base_synthetique, tmp_path)
    chemin = chemin_table(racine, nom)
    lire = pd.read_csv if chemin.suffix == ".csv" else pd.read_excel
    df = lire(chemin).sample(frac=1.0, random_state=7)
    if chemin.suffix == ".csv":
        df.to_csv(chemin, index=False)
    else:
        df.to_excel(chemin, index=False)
    t = construire_candidats(lire_tables(racine), Path(base_synthetique["dossier_edf"])).table
    pd.testing.assert_frame_equal(t, candidats.table)
    assert (t["fin_s"] >= t["onset_s"]).all()


def test_debut_non_arrondi(candidats):
    """L'arrondi au millième ne sert qu'à la clé : un début calé sur un échantillon
    et une durée nulle donnent fin = début, sans durée négative."""
    t = candidats.table
    sous_ms = (t["onset_s"] * 1000 - t["onset_ms"]).abs() > 1e-6
    nulles = t["duree_stim_s"] == 0
    assert (sous_ms & nulles).any()
    assert (t["duree_stim_s"] >= 0).all()


def test_metadonnees_en_double_contradictoires_refusees(base_synthetique, tmp_path):
    racine = _copie_pipeline(base_synthetique, tmp_path)
    chemin = chemin_table(racine, "epochs_faux")
    m = pd.read_excel(chemin)
    double = m[m["episode_ok"]].iloc[[0]].copy()
    double["fin"] = double["fin"] + 1.0
    double["duree_annot_s"] = double["duree_annot_s"] + 1.0
    pd.concat([m, double]).to_excel(chemin, index=False)
    with pytest.raises(ErreurEntrees, match="métadonnées : 2 lignes partagent une même clé"):
        construire_candidats(lire_tables(racine), Path(base_synthetique["dossier_edf"]))


def test_metadonnees_en_double_identiques_acceptees(base_synthetique, candidats, tmp_path):
    racine = _copie_pipeline(base_synthetique, tmp_path)
    chemin = chemin_table(racine, "epochs_clap")
    m = pd.read_excel(chemin)
    pd.concat([m, m.iloc[[0, 1]]]).to_excel(chemin, index=False)
    t = construire_candidats(lire_tables(racine), Path(base_synthetique["dossier_edf"])).table
    pd.testing.assert_frame_equal(t, candidats.table)


def test_rangs_en_double_contradictoires_refuses(base_synthetique, tmp_path):
    racine = _copie_pipeline(base_synthetique, tmp_path)
    chemin = chemin_table(racine, "rangs")
    r = pd.read_csv(chemin)
    double = r[r["feature"] == "I_R"].iloc[[0]].copy()
    double["q"] = double["q"] + 0.5
    pd.concat([r, double]).to_csv(chemin, index=False)
    with pytest.raises(ErreurEntrees, match="rangs \\(feature I_R\\) : 2 lignes"):
        construire_candidats(lire_tables(racine), Path(base_synthetique["dossier_edf"]))


def test_bruit_de_fin_inferieur_a_1_ms_corrige(base_synthetique, candidats, tmp_path):
    """fin < onset_s de moins d'1 ms (écriture des nombres) : fin ramenée à onset_s."""
    racine = _copie_pipeline(base_synthetique, tmp_path)
    chemin = chemin_table(racine, "epochs_faux")
    m = pd.read_excel(chemin)
    k = m.index[m["episode_ok"] & (m["duree_annot_s"] == 0)][:4]
    assert len(k) == 4
    m.loc[k, "fin"] = m.loc[k, "onset_s"] - 1e-12
    m.to_excel(chemin, index=False)
    t = construire_candidats(lire_tables(racine), Path(base_synthetique["dossier_edf"])).table
    assert (t["fin_s"] >= t["onset_s"]).all()
    pd.testing.assert_frame_equal(t, candidats.table)


def test_fin_avant_le_debut_refusee(base_synthetique, tmp_path):
    racine = _copie_pipeline(base_synthetique, tmp_path)
    chemin = chemin_table(racine, "epochs_faux")
    m = pd.read_excel(chemin)
    inclus = set(pd.read_csv(chemin_table(racine, "eeg_inclus"))["eeg"])
    k = m.index[m["episode_ok"] & m["file"].str.removesuffix(".edf").isin(inclus)][:3]
    m.loc[k, "fin"] = m.loc[k, "onset_s"] - 1.0
    m.to_excel(chemin, index=False)
    with pytest.raises(ErreurEntrees, match="fin < onset_s après jointure .* : faux 3"):
        construire_candidats(lire_tables(racine), Path(base_synthetique["dossier_edf"]))


def test_verifier_affiche_l_erreur_de_jointure(base_synthetique, tmp_path, capsys):
    import yaml

    from preparation import preparer_segments as ps

    racine = _copie_pipeline(base_synthetique, tmp_path)
    chemin = chemin_table(racine, "epochs_pince")
    m = pd.read_excel(chemin)
    k = m.index[m["episode_ok"]][:2]
    m.loc[k, "fin"] = m.loc[k, "onset_s"] - 1.0
    m.to_excel(chemin, index=False)
    cfg = yaml.safe_load(Path(base_synthetique["config_local"]).read_text(encoding="utf-8"))
    cfg["racine_pipeline"] = str(racine)
    p = tmp_path / "config_local.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    code = ps.main(["--verifier", "--config", str(p)])
    texte = capsys.readouterr().out
    assert code == 1
    assert "4. Éligibilité" in texte
    assert "ERREUR : fin < onset_s après jointure aux métadonnées : pince 2" in texte


# --------------------------------------------------------------------------
# EDF réels : annotations en latin-1, fichiers corrompus

ACCENTS_UTF8 = {
    "appel pr\u00e9nom": "appel pr\u00e9enom",  # é (2 octets UTF-8) → é latin-1 + « e »
    "Imp\u00e9dance": "Imp\u00e9edance",
    "Pince trap\u00e8ze": "Pince trap\u00e8eze",
}


def _edf_latin1(base: dict, dossier: Path) -> Path:
    """Copie d'un EDF synthétique dont une annotation accentuée est réécrite en
    latin-1, à longueur égale (cas des EDF de l'étude)."""
    for chemin in sorted(Path(base["dossier_edf"]).glob("*.edf")):
        brut = chemin.read_bytes()
        for utf8, latin in ACCENTS_UTF8.items():
            if utf8.encode() in brut:
                cible = dossier / chemin.name
                cible.write_bytes(brut.replace(utf8.encode(), latin.encode("latin1")))
                return cible
    pytest.skip("aucune annotation accentuée dans la base synthétique")


def test_edf_annotations_latin1(base_synthetique, tmp_path):
    import mne

    chemin = _edf_latin1(base_synthetique, tmp_path)
    with pytest.raises(Exception, match="latin1"):  # le défaut de MNE échoue bien
        mne.io.read_raw_edf(chemin, preload=False, verbose="ERROR")
    info = lire_info_edf(chemin)
    assert not info.manquantes or info.manquantes == ["O2"]
    from preparation.extraction import extraire_segment

    s = extraire_segment(info, 100.0, 102.0)
    assert s.donnees.shape[0] >= 8


def test_edf_illisible_ecarte(base_synthetique, tmp_path):
    dossier = tmp_path / "edf"
    shutil.copytree(base_synthetique["dossier_edf"], dossier)
    inclus = [e for e in base_synthetique["eeg"] if e["inclus"]][0]["eeg"]
    (dossier / f"{inclus}.edf").write_bytes(b"pas un EDF" * 10)
    cfg = lire_config(Path(base_synthetique["config_local"]))
    t = construire_candidats(lire_tables(cfg.racine_pipeline), dossier).table
    assert set(t.loc[t["eeg"] == inclus, "motif_exclusion"]) == {"EDF illisible"}


def test_diagnostic_durees(base_synthetique, tmp_path):
    racine = _copie_pipeline(base_synthetique, tmp_path)
    chemin = chemin_table(racine, "epochs_faux")
    m = pd.read_excel(chemin)
    k = m.index[m["episode_ok"]][:3]
    m.loc[k, "fin"] = m.loc[k, "onset_s"] - 5.0  # fin avant le début
    m.loc[k, "duree_annot_s"] = np.nan
    m.to_excel(chemin, index=False)
    tables = lire_tables(racine)
    d = diagnostic_durees(tables)["faux"]
    assert d["duree_annot_s manquante"] == 3 and d["−60 ≤ fin − onset_s < 0 s"] == 3
    assert diagnostic_durees(tables)["appel"]["0 ≤ fin − onset_s ≤ 60 s"] > 0
    c = controles_appariement(tables)
    assert c["métadonnées où fin ≠ onset_s + duree_annot_s (> 1 ms ou manquant)"] == 3
    assert float(d["min de fin − onset_s (s)"]) == pytest.approx(-5.0)
    assert float(d["écart max d'onset_s, épisodes et métadonnées (s)"]) < 1e-3


def test_episodes_d_eeg_non_inclus_sans_rangs_normaux(base_synthetique):
    """Les rangs ne couvrent que les EEG inclus : pas d'alerte pour les autres."""
    cfg = lire_config(Path(base_synthetique["config_local"]))
    tables = lire_tables(cfg.racine_pipeline)
    non_inclus = [e["eeg"] for e in base_synthetique["eeg"] if not e["inclus"]]
    tables.rangs = tables.rangs[~tables.rangs["eeg"].isin(non_inclus)]
    assert controles_appariement(tables)["épisodes réels d'EEG inclus absents des rangs"] == 0
