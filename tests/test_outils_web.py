"""Générateurs des fichiers et des données de test de l'application web (§ 6.3, § 9)."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest
from scipy import signal

from outils import generer_filtres_sos as gfs
from outils import generer_paquet_demo as gpd
from outils import generer_references_filtres as grf
from preparation import construire_paquets as cp
from preparation import relec
from preparation.config import RACINE_DEPOT, charger_lecture, fenetre_echantillons


def test_filtres_sos_a_jour():
    assert gfs.main(["--verifier"]) == 0


def _filtfilt_comme_le_navigateur(r: dict, x: np.ndarray) -> np.ndarray:
    """Même algorithme que web/src/signal/filtres.ts, à partir du JSON seulement."""
    sos, zi, p = np.array(r["sos"]), np.array(r["zi"]), r["padlen"]
    ext = np.concatenate([2 * x[0] - x[p:0:-1], x, 2 * x[-1] - x[-2 : -p - 2 : -1]])
    y, _ = signal.sosfilt(sos, ext, zi=zi * ext[0])
    y = y[::-1]
    y, _ = signal.sosfilt(sos, y, zi=zi * y[0])
    return y[::-1][p:-p]


@pytest.mark.parametrize("cle", ["0.16|15|1", "0.5|70|1", "2|35|0", "1|30|0"])
def test_algorithme_du_navigateur_egal_a_sosfiltfilt(cle):
    r = gfs.calculer()["reglages"][cle]
    x = np.random.default_rng(1).standard_normal(5000).cumsum()
    attendu = signal.sosfiltfilt(np.array(r["sos"]), x)
    assert np.max(np.abs(_filtfilt_comme_le_navigateur(r, x) - attendu)) < 1e-9 * np.max(
        np.abs(attendu)
    )


def test_reglages_proposes():
    t = json.loads(gfs.FICHIER.read_text(encoding="utf-8"))
    assert t["fs_Hz"] == 256
    assert len(t["reglages"]) == 4 * 4 * 2
    f = charger_lecture()["filtres"]
    assert gfs.cle(f["passe_haut_Hz"], f["passe_bas_Hz"], True) in t["reglages"]


def test_references_hors_du_depot(tmp_path):
    with pytest.raises(SystemExit):
        grf.generer(RACINE_DEPOT / "tmp_refs")
    grf.generer(tmp_path)
    index = json.loads((tmp_path / "references.json").read_text())
    assert len(index["references"]) == 32
    assert (tmp_path / "signal.f64").stat().st_size == 8 * index["n"]


def test_paquet_demo(tmp_path):
    with pytest.raises(SystemExit):
        gpd.generer(RACINE_DEPOT / "tmp_demo")
    r = gpd.generer(tmp_path)
    p = relec.ouvrir_paquet(r["chemin"], gpd.MOT_DE_PASSE_DEMO.lower().replace("-", " "))
    plan = p.index["plan"]
    assert [ligne["bloc"] for ligne in plan] == list(gpd.BLOCS)
    assert all(ligne["entrainement"] == (ligne["bloc"] == 0) for ligne in plan)
    assert p.index["lecteur"] == gpd.LECTEUR_DEMO
    assert cp.motifs_interdits(json.dumps(p.index)) == []
    lecture = p.index["config_lecture"]
    avant = -lecture["fenetre_affichee_s"][0] + lecture["marge_filtre_s"]
    apres = lecture["fenetre_affichee_s"][1] + lecture["marge_filtre_s"]
    for ligne in plan:
        meta, donnees = p.segment(ligne["store_id"])
        assert sorted(meta) == sorted(relec.CLES_META)
        assert meta["i_t0"] == round(avant * 256)
        assert meta["n_utile"] == meta["n_total"] == round((avant + apres) * 256)
        assert np.abs(donnees[:8]).max() > 0
    with pytest.raises(relec.MotDePasseIncorrect):
        relec.ouvrir_paquet(r["chemin"], "ABCD-EFGH-JKLM-NPQR")


def test_paquet_demo_options(tmp_path):
    gpd.main([str(tmp_path), "--lecteur", "CONS", "--version-attendue", "9.9.9"])
    p = relec.ouvrir_paquet(tmp_path / gpd.NOM_PAQUET, gpd.MOT_DE_PASSE_DEMO)
    assert p.index["lecteur"] == "CONS"
    assert p.index["version_app_attendue"] == "9.9.9"
    sha = (tmp_path / (gpd.NOM_PAQUET + ".sha256")).read_text(encoding="utf-8").split()[0]
    assert sha == hashlib.sha256((tmp_path / gpd.NOM_PAQUET).read_bytes()).hexdigest()


def test_paquet_dents_de_scie(tmp_path):
    """Motif de contrôle du sens du temps : première chute exactement à t = 0 (40 s
    après le début de la fenêtre affichée), rampes croissantes ensuite."""
    gpd.main([str(tmp_path), "--dents-de-scie"])
    p = relec.ouvrir_paquet(tmp_path / gpd.NOM_PAQUET, gpd.MOT_DE_PASSE_DEMO)
    lecture = p.index["config_lecture"]
    k = relec.VOIES.index("T3")
    a = gpd.AMPLITUDE_DENTS_UV
    for ligne in p.index["plan"]:
        meta, donnees = p.segment(ligne["store_id"])
        assert meta["ecg_present"] is False
        assert not np.any(np.delete(donnees, k, axis=0))  # seule T3 porte le motif
        t3 = donnees[k] * meta["echelles_uV"][k]
        i0, fs = meta["i_t0"], meta["fs"]
        debut_affiche = i0 + round(lecture["fenetre_affichee_s"][0] * fs)
        assert i0 - debut_affiche == 40 * 256  # le marqueur tombe à 40 s
        assert t3[i0 - 1] == pytest.approx(a, abs=0.1)  # plateau juste avant
        assert t3[i0] == pytest.approx(0, abs=0.1)  # chute exactement à t = 0
        assert np.all(np.diff(t3[i0 : i0 + 256]) > 0)  # rampe croissante sur 1 s
        assert t3[i0 + 256] == pytest.approx(0, abs=0.1)  # chute suivante à t = 1 s
        assert not np.any(t3[: i0 - 256])  # rien avant −1 s


@pytest.mark.parametrize("k", range(len(gpd.SCENARIOS)))
def test_demo_modification_commence_apres_le_marqueur(k):
    """Sur le signal simulé, la modification (effet ou artefact musculaire) commence
    entre 0 et 2 s après le marqueur (échantillon i_t0) : à graine égale, le scénario
    et sa version sans modification sont identiques avant, et diffèrent ensuite."""
    from dataclasses import replace

    s = gpd.SCENARIOS[k]
    assert 0.5 <= s.latence_s <= 1.5
    lecture = charger_lecture()
    i_t0, apres = fenetre_echantillons(lecture)
    n = i_t0 + apres
    x = gpd.simuler(np.random.default_rng(k), s, n, i_t0)
    neutre = gpd.simuler(np.random.default_rng(k), replace(s, effet="aucun", muscle=False), n, i_t0)
    differe = np.flatnonzero(np.any(np.abs(x - neutre) > 1e-9, axis=0))
    if s.effet == "aucun" and not s.muscle:
        assert differe.size == 0
        return
    assert differe.size > 0
    assert i_t0 <= differe[0] <= i_t0 + 2 * round(gpd.FS)
    assert differe[0] >= i_t0 + round(0.5 * gpd.FS)  # latence d'au moins 0,5 s
