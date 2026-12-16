"""Tests du générateur de base synthétique (preparation/generer_base_synthetique.py)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import mne
import numpy as np
import pandas as pd
import pytest
import yaml

from outils.verifier_absence_donnees import MOTIFS_CODES_TEXTE
from preparation import generer_base_synthetique as gbs

RACINE = Path(__file__).resolve().parents[1]
mne.set_log_level("ERROR")

COLONNES_ATTENDUES = {
    "riemann/reactivite_P_rangs_appels_toutes.csv": [
        "eeg", "pid", "appel", "onset_s", "feature", "q", "type",
    ],
    "riemann/reactivite_P_episodes_toutes.csv": [
        "evenement", "eeg", "pid", "episode", "onset_s", "type", "dt_prec_stim_s",
        "type_prec_stim",
    ],
    "riemann/reactivite_P_eeg_toutes.csv": ["eeg", "pid"],
    "riemann/inventaire_annotations.csv": ["file", "onset_s", "duration_s", "type", "ignoree"],
    **{
        f"epochs/{k}_10s_metadata.xlsx": [
            "file", "onset_s", "fin", "duree_annot_s", "episode_ok", "n_ok_pre", "n_ok_post",
            "fs_orig",
        ] + (["dt_prec_s", "dt_suiv_s"] if k == "faux" else [])
        for k in ("appel", "clap", "pince", "faux")
    },
}  # fmt: skip


def _lire(racine: Path, relatif: str) -> pd.DataFrame:
    chemin = racine / relatif
    return pd.read_csv(chemin) if chemin.suffix == ".csv" else pd.read_excel(chemin)


def _raw(dossier: Path, eeg: str) -> mne.io.BaseRaw:
    return mne.io.read_raw_edf(dossier / "edf" / f"{eeg}.edf", preload=True)


# --------------------------------------------------------------------------
# Sécurité du générateur


def test_refuse_d_ecrire_dans_le_depot():
    with pytest.raises(ValueError, match="dépôt"):
        gbs.generer(RACINE / "base_interdite", n_eeg=8, duree_s=300)
    assert not (RACINE / "base_interdite").exists()


def test_refuse_un_dossier_non_vide(tmp_path: Path):
    (tmp_path / "existant.txt").write_text("x")
    with pytest.raises(ValueError, match="pas vide"):
        gbs.generer(tmp_path, n_eeg=8, duree_s=300)


def test_cli_refuse_le_depot():
    r = subprocess.run(
        [sys.executable, str(RACINE / "preparation" / "generer_base_synthetique.py"), str(RACINE)],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 2 and "dépôt" in r.stderr


def test_n_ecrit_que_dans_le_dossier_cible(dossier_base: Path):
    assert sorted(p.name for p in dossier_base.iterdir()) == [
        "config_local.yaml", "edf", "pipeline", "relecture_secret", "verite_synthetique.json",
    ]  # fmt: skip
    statut = subprocess.run(
        ["git", "status", "--porcelain", "--ignored"], cwd=RACINE, capture_output=True, text=True
    ).stdout
    for ext in (".edf", ".csv", ".xlsx"):
        assert ext not in statut


# --------------------------------------------------------------------------
# Déterminisme


def _empreinte_base(dossier: Path) -> dict:
    sortie = {}
    for f in sorted(dossier.rglob("*")):
        if f.suffix in (".edf", ".csv", ".yaml", ".json"):
            contenu = f.read_bytes().replace(str(dossier).encode(), b"<DOSSIER>")
            sortie[str(f.relative_to(dossier))] = contenu
        elif f.suffix == ".xlsx":  # l'horodatage interne du classeur varie
            sortie[str(f.relative_to(dossier))] = pd.read_excel(f).to_csv().encode()
    return sortie


def test_determinisme_a_graine_egale(tmp_path: Path):
    a = gbs.generer(tmp_path / "a", graine=7, n_eeg=8, duree_s=300)
    b = gbs.generer(tmp_path / "b", graine=7, n_eeg=8, duree_s=300)
    c = gbs.generer(tmp_path / "c", graine=8, n_eeg=8, duree_s=300)
    ea, eb, ec = (_empreinte_base(tmp_path / x) for x in "abc")
    assert ea == eb
    assert ea.keys() != ec.keys() or ea != ec
    assert [e["eeg"] for e in a["eeg"]] == [e["eeg"] for e in b["eeg"]]
    assert [e["eeg"] for e in a["eeg"]] != [e["eeg"] for e in c["eeg"]]


def test_metadonnees(base_synthetique, dossier_base: Path):
    """Les épisodes analysés sont exactement les époques dont episode_ok est vrai."""
    racine = dossier_base / "pipeline"
    episodes = _lire(racine, "riemann/reactivite_P_episodes_toutes.csv")
    fs = {e["eeg"]: e["fs"] for e in base_synthetique["eeg"]}
    for k in ("appel", "clap", "pince", "faux"):
        m = _lire(racine, f"epochs/{k}_10s_metadata.xlsx")
        assert (~m["episode_ok"]).any(), k  # des époques rejetées existent
        np.testing.assert_allclose(m["fin"], m["onset_s"] + m["duree_annot_s"], atol=1e-3)
        eeg = m["file"].str.removesuffix(".edf")
        assert (m["fs_orig"] == eeg.map(fs)).all()
        ok = set(zip(eeg[m["episode_ok"]], m.loc[m["episode_ok"], "onset_s"].round(3),
                     strict=True))  # fmt: skip
        sel = episodes[
            (episodes["type"] == k) if k != "faux" else (episodes["evenement"] == "faux")
        ]
        assert set(zip(sel["eeg"], sel["onset_s"].round(3), strict=True)) == ok


# --------------------------------------------------------------------------
# EDF


def test_edf_lisibles_par_mne(base_synthetique, dossier_base: Path):
    eegs = base_synthetique["eeg"]
    assert len(eegs) == 12
    assert len(list((dossier_base / "edf").glob("*.edf"))) == 12
    frequences = []
    for e in eegs:
        raw = _raw(dossier_base, e["eeg"])
        fs = raw.info["sfreq"]
        frequences.append(fs)
        assert fs == e["fs"]
        assert raw.n_times / fs == pytest.approx(1200.0)
        attendues = [lib for v, lib in e["libelles_voies"].items() if v != e["voie_manquante"]]
        assert set(attendues) <= set(raw.ch_names)
        # Les annotations de l'EDF sont celles de la vérité de terrain.
        assert len(raw.annotations) == len(e["evenements"])
        np.testing.assert_allclose(
            raw.annotations.onset, [ev["onset_s"] for ev in e["evenements"]], atol=1e-3
        )
        assert list(raw.annotations.description) == [ev["libelle"] for ev in e["evenements"]]
    assert sorted(set(frequences)) == [256.0, 512.0]
    assert frequences.count(512.0) == 1


def test_cas_particuliers_des_voies(base_synthetique, dossier_base: Path):
    eegs = base_synthetique["eeg"]
    ecg = [e["libelle_ecg"] for e in eegs]
    assert None in ecg and "ECG" in ecg and "EKG" in ecg
    tous_libelles = {lib for e in eegs for lib in e["libelles_voies"].values()}
    assert any("T3" in lib for lib in tous_libelles) and any("T7" in lib for lib in tous_libelles)
    assert any(lib.isupper() for lib in tous_libelles)
    assert sum(e["voie_manquante"] is not None for e in eegs) == 1
    plate = [e for e in eegs if e["voie_plate"]]
    assert len(plate) == 1
    raw = _raw(dossier_base, plate[0]["eeg"])
    donnees = raw.get_data(picks=[plate[0]["libelles_voies"][plate[0]["voie_plate"]]])
    assert np.ptp(donnees) == 0.0
    autres = raw.get_data(picks=[plate[0]["libelles_voies"]["C3"]]) * 1e6
    assert 5.0 < autres.std() < 200.0  # µV, ordre de grandeur d'un EEG


def test_en_tete_edf_contient_des_champs_a_effacer(base_synthetique, dossier_base: Path):
    """Les EDF synthétiques ont, comme les vrais, un en-tête patient et une date :
    la préparation (J2) devra prouver qu'ils ne fuient pas."""
    e = base_synthetique["eeg"][0]
    entete = (dossier_base / "edf" / f"{e['eeg']}.edf").read_bytes()[:256].decode("ascii")
    assert "SYNTHETIQUE" in entete and e["pid"] in entete
    assert "Startdate" in entete


def _puissance(s: np.ndarray, fs: float, f_min: float, f_max: float) -> float:
    """Puissance spectrale de ``s`` dans la bande [f_min ; f_max] (Hz), unités arbitraires."""
    f = np.fft.rfftfreq(len(s), 1 / fs)
    return float(np.sum(np.abs(np.fft.rfft(s - s.mean()))[(f >= f_min) & (f <= f_max)] ** 2))


def test_reponses_simulees_visibles(base_synthetique, dossier_base: Path):
    """Sanité physiologique : après un « ralentissement », la puissance 1–2,5 Hz augmente."""
    rapports = []
    for e in base_synthetique["eeg"]:
        evs = [ev for ev in e["evenements"] if ev["reponse"] == "ralentissement"]
        if not evs:
            continue
        raw = _raw(dossier_base, e["eeg"])
        fs = raw.info["sfreq"]
        x = raw.get_data(picks=[e["libelles_voies"]["C3"]])[0]
        for ev in evs:
            i0 = int(ev["onset_s"] * fs)
            n = int(8 * fs)
            if i0 - n < 0 or i0 + int(2 * fs) + n > len(x):
                continue
            avant, apres = x[i0 - n : i0], x[i0 + int(2 * fs) : i0 + int(2 * fs) + n]

            rapports.append(_puissance(apres, fs, 1.0, 2.5) / _puissance(avant, fs, 1.0, 2.5))
    assert len(rapports) >= 3
    assert np.median(rapports) > 2.0


# --------------------------------------------------------------------------
# Tables du pipeline


def test_colonnes_des_tables(dossier_base: Path):
    racine = dossier_base / "pipeline"
    for relatif, colonnes in COLONNES_ATTENDUES.items():
        t = _lire(racine, relatif)
        assert set(colonnes) <= set(t.columns), relatif
        assert len(t) > 0, relatif


def test_coherence_des_tables(base_synthetique, dossier_base: Path):
    racine = dossier_base / "pipeline"
    rangs = _lire(racine, "riemann/reactivite_P_rangs_appels_toutes.csv")
    episodes = _lire(racine, "riemann/reactivite_P_episodes_toutes.csv")
    inventaire = _lire(racine, "riemann/inventaire_annotations.csv")
    inventaire["eeg"] = inventaire["file"].str.removesuffix(".edf")

    assert set(rangs["type"]) == {"appel", "clap", "pince"}
    assert set(episodes["evenement"]) == {"vrai", "faux"}

    def cles(df):
        return set(zip(df["eeg"], df["onset_s"].round(3), strict=True))

    stims = cles(rangs)
    # Chaque stimulation analysée a une ligne I_R, un épisode et une annotation.
    assert cles(rangs[rangs["feature"] == "I_R"]) == stims
    inclus = {e["eeg"] for e in base_synthetique["eeg"] if e["inclus"]}
    vrais = episodes[episodes["evenement"] == "vrai"]
    assert stims == cles(vrais[vrais["eeg"].isin(inclus)])  # rangs : EEG inclus seulement
    assert cles(vrais[~vrais["eeg"].isin(inclus)])  # épisodes d'EEG non inclus : présents
    assert stims <= cles(inventaire)
    # Des erreurs d'arrondi existent : l'appariement doit se faire au millième.
    assert (rangs["onset_s"] != rangs["onset_s"].round(3)).any()

    # Les annotations non analysées existent aussi (mixte, autre, ignorées).
    assert {"mixte", "autre"} <= set(inventaire["type"])
    ignorees = inventaire[inventaire["ignoree"]]
    assert len(ignorees) and set(ignorees["type"]) & {"appel", "clap", "pince"}


def test_fantomes(base_synthetique, dossier_base: Path):
    racine = dossier_base / "pipeline"
    faux = _lire(racine, "epochs/faux_10s_metadata.xlsx")
    for e in base_synthetique["eeg"]:
        durees_reelles = {
            round(ev["duree_s"], 3)
            for ev in e["evenements"]
            if ev["classe"] in ("appel", "clap", "pince")
        }
        lignes = faux[faux["file"] == f"{e['eeg']}.edf"]
        assert len(lignes) >= 5
        # Débuts calés sur un échantillon, pas sur la milliseconde.
        n_ech = lignes["onset_s"] * e["fs"]
        assert ((n_ech - n_ech.round()).abs() < 1e-3).all()
        assert set(lignes["duree_annot_s"].round(3)) <= durees_reelles | {0.0}
        # Un fantôme ne recouvre aucune annotation (± 20 s).
        for f in e["fantomes"]:
            for ev in e["evenements"]:
                assert (
                    f["onset_s"] >= ev["onset_s"] + ev["duree_s"] + 20
                    or ev["onset_s"] >= f["onset_s"] + f["duree_s"] + 20
                )


def test_eeg_inclus(base_synthetique, dossier_base: Path):
    inclus = _lire(dossier_base / "pipeline", "riemann/reactivite_P_eeg_toutes.csv")
    tous = {e["eeg"] for e in base_synthetique["eeg"]}
    assert len(tous - set(inclus["eeg"])) == 1  # un EDF présent mais non inclus


def test_cas_limites_du_tirage(base_synthetique):
    """Bords d'enregistrement, stimulations rapprochées, patients sans clap,
    patients à plusieurs EEG : les cas que la préparation (J2) doit gérer."""
    eegs = base_synthetique["eeg"]
    stims = [
        (e, ev)
        for e in eegs
        for ev in e["evenements"]
        if ev["classe"] in ("appel", "clap", "pince")
    ]
    hors_fenetre = [
        ev
        for e, ev in stims
        if ev["onset_s"] - 45 < 0 or ev["onset_s"] + ev["duree_s"] + 45 > e["duree_s"]
    ]
    assert hors_fenetre

    def a_un_voisin(e, ev):
        a, b = ev["onset_s"] - 40, ev["onset_s"] + ev["duree_s"] + 40
        return any(
            autre is not ev
            and autre["classe"] in ("appel", "clap", "pince", "mixte")
            and autre["onset_s"] < b
            and autre["onset_s"] + autre["duree_s"] > a
            for autre in e["evenements"]
        )

    avec_voisin = sum(a_un_voisin(e, ev) for e, ev in stims)
    assert 0 < avec_voisin < len(stims)

    par_patient: dict[str, list] = {}
    for e in eegs:
        par_patient.setdefault(e["pid"], []).append(e)
    assert any(len(v) >= 2 for v in par_patient.values())
    sans_clap = [
        pid
        for pid, v in par_patient.items()
        if not any(ev["classe"] == "clap" for e in v for ev in e["evenements"])
    ]
    assert sans_clap
    assert any(ev["reponse"] for _, ev in stims) and any(not ev["reponse"] for _, ev in stims)


def test_codes_synthetiques(base_synthetique):
    """Les identifiants imitent les vrais (pour tester la pseudonymisation en J2),
    et les numérotations RC et NEU sont indépendantes."""
    eegs = base_synthetique["eeg"]
    motif_rc, motif_pt, motif_neu = MOTIFS_CODES_TEXTE
    for e in eegs:
        assert motif_rc.search(e["eeg"]) and motif_neu.search(e["eeg"])
        assert motif_pt.fullmatch(e["pid"])
    rc = [int(motif_rc.search(e["eeg"]).group()[2:]) for e in eegs]
    neu = [int(motif_neu.search(e["eeg"]).group()[3:]) for e in eegs]
    assert np.argsort(rc).tolist() != np.argsort(neu).tolist()
    assert any(any(c.isdigit() for c in e["eeg"].split("_")[-1]) and len(e["eeg"].split("_")) == 3
               for e in eegs)  # certains noms contiennent une date  # fmt: skip


def test_config_locale_de_test(dossier_base: Path):
    exemple = yaml.safe_load((RACINE / "config_local.exemple.yaml").read_text(encoding="utf-8"))
    config = yaml.safe_load((dossier_base / "config_local.yaml").read_text(encoding="utf-8"))

    def structure(d):
        return {k: structure(v) if isinstance(v, dict) else None for k, v in d.items()}

    assert structure(config) == structure(exemple)

    def feuilles(d):
        for v in d.values():
            yield from feuilles(v) if isinstance(v, dict) else [v]

    assert None not in list(feuilles(config))
    for chemin in ("dossier_edf", "racine_pipeline", "dossier_secret"):
        assert Path(config[chemin]).is_dir()
