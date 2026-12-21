"""Construction des paquets (§ 4.6, § 4.9, § 5) sur la base synthétique, de bout en bout.

Paramètres du tirage : valeurs arbitraires de test (voir test_preparer_segments.py).
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from outils import verifier_absence_donnees as vad
from preparation import construire_paquets as cp
from preparation import preparer_segments as ps
from preparation import relec
from preparation.config import charger_lecture, lire_config
from preparation.extraction import SegmentExtrait, ecrire_cache
from tests.test_preparer_segments import _config, _graine_faisable

NOMS = [cp.nom_paquet(lec, ph) for ph in (1, 2) for lec in ("L1", "L2")]


@pytest.fixture(scope="module")
def prep(base_synthetique, tmp_path_factory):
    """Une préparation complète, sans paquets."""
    tmp = tmp_path_factory.mktemp("paquets")
    chemin = _config(base_synthetique, tmp, graine=None)
    graine = _graine_faisable(chemin)
    (tmp / "secret" / "graine.txt").write_text(f"{graine:032x}\n", encoding="ascii")
    eng = tmp / "engagements"
    assert ps.main(["--config", str(chemin), "--dossier-engagements", str(eng)]) == 0
    return {"tmp": tmp, "config": chemin, "secret": tmp / "secret", "engagements": eng}


def _copie(prep, tmp_path) -> dict:
    """Copie indépendante de la préparation (secret, engagements, config)."""
    cfg_txt = prep["config"].read_text(encoding="utf-8")
    shutil.copytree(prep["secret"], tmp_path / "secret")
    shutil.copytree(prep["engagements"], tmp_path / "engagements")
    cfg = tmp_path / "config_local.yaml"
    cfg.write_text(cfg_txt.replace(str(prep["secret"]), str(tmp_path / "secret")), "utf-8")
    return {"config": cfg, "secret": tmp_path / "secret", "engagements": tmp_path / "engagements"}


def _lancer(d: dict, *options: str) -> int:
    return cp.main(
        ["--config", str(d["config"]), "--dossier-engagements", str(d["engagements"]), *options]
    )


@pytest.fixture(scope="module")
def construits(prep, tmp_path_factory):
    d = _copie(prep, tmp_path_factory.mktemp("construits"))
    d["code"] = _lancer(d)
    return d


def _mots_de_passe(secret: Path) -> dict[str, str]:
    lignes = (secret / cp.NOM_MOTS_DE_PASSE).read_text(encoding="ascii").splitlines()
    return dict(ligne.split() for ligne in lignes)


def test_paquets_construits(construits):
    assert construits["code"] == 0
    for nom in NOMS:
        assert (construits["secret"] / "paquets" / nom).is_file()
    mdp = _mots_de_passe(construits["secret"])
    assert sorted(mdp) == sorted(NOMS)
    for m in mdp.values():
        assert re.fullmatch(r"([23456789A-HJ-NP-Z]{4}-){3}[23456789A-HJ-NP-Z]{4}", m)
    assert len(set(mdp.values())) == 4
    assert (construits["secret"] / cp.NOM_JOURNAL).is_file()


def test_console_sans_mot_de_passe(prep, tmp_path, capsys):
    d = _copie(prep, tmp_path)
    assert _lancer(d) == 0
    sortie = capsys.readouterr()
    texte = sortie.out + sortie.err
    for m in _mots_de_passe(d["secret"]).values():
        assert m not in texte and m.replace("-", "") not in texte
    assert "conformes" in texte
    for motif in vad.MOTIFS_CODES_TEXTE:
        assert not re.search(motif, texte)


def test_contenu_des_paquets(construits):
    mdp = _mots_de_passe(construits["secret"])
    cfg = lire_config(construits["config"])
    cle = pd.read_csv(construits["secret"] / "cle_segments.csv", keep_default_na=False)
    tailles = set()
    for nom in NOMS:
        lecteur, phase = nom[7:9], int(nom[-7])
        p = relec.ouvrir_paquet(construits["secret"] / "paquets" / nom, mdp[nom])
        tailles.add(p.entete["taille_bloc_chiffre"])
        assert (p.index["lecteur"], p.index["phase"]) == (lecteur, phase)
        assert p.index["plan"] == cp.lire_plan(
            construits["secret"] / f"plan_{lecteur}_phase{phase}.csv"
        )
        assert p.index["config_lecture"] == cfg.lecture
        assert p.index["version_app_attendue"] == cp.version_app()
        attendus = set(cle.loc[cle["phase"] == phase, "store_id"])
        assert set(p.index["blocs"]) == attendus
        assert p.entete["n_blocs_chiffres"] == len(attendus) + 1
        # L'entraînement n'est que dans les paquets de phase 1.
        ent = {x["store_id"] for x in p.index["plan"] if x["entrainement"]}
        assert bool(ent) == (phase == 1)
    assert len(tailles) == 1


def test_signaux_conformes_au_cache(construits):
    """Déchiffrement d'essai indépendant : signal du cache à un demi-pas près."""
    mdp = _mots_de_passe(construits["secret"])
    nom = cp.nom_paquet("L2", 1)
    p = relec.ouvrir_paquet(construits["secret"] / "paquets" / nom, mdp[nom])
    lecture = lire_config(construits["config"]).lecture
    cache = cp.Cache(construits["secret"] / "cache_signaux_phase1.h5", 0.1, lecture)
    # Fenêtre fixe autour du début : (40 + 5) s de part et d'autre, à 256 Hz.
    avant = apres = 45 * 256
    try:
        for sid in list(p.index["blocs"])[:10]:
            meta, donnees = p.segment(sid)
            assert (meta["i_t0"], meta["n_utile"], meta["n_total"]) == (avant, 90 * 256, 90 * 256)
            x, voies, attrs = cache.brut(sid)
            i_t0 = int(attrs["i_t0"])
            debut = i_t0 - avant
            assert debut >= 0 and i_t0 + apres <= int(attrs["n_utile"])
            for i, v in enumerate(voies):
                k = relec.VOIES.index(v)
                e = meta["echelles_uV"][k]
                attendu = x[i, debut : i_t0 + apres]
                assert np.abs(donnees[k] * e - attendu).max() <= e / 2 + 1e-3
    finally:
        cache.fermer()


def test_rampe_dans_l_ordre_du_temps(tmp_path):
    """Une rampe croissante traverse cache → paquet chiffré → lecture sans être
    retournée ; l'échantillon i_t0 est le début de la stimulation, 40 s après le
    début de la fenêtre affichée."""
    lecture = charger_lecture()
    fs = 256
    n, i_t0 = 100 * fs, 47 * fs  # extrait plus long que la fenêtre, onset décalé
    t = (np.arange(n) - i_t0) / fs
    voies = ["Fp1", "Fp2", "T3", "C3", "C4", "T4", "O1", "O2"]
    x = np.zeros((8, n), dtype=np.float32)
    x[2] = 100 * t  # T3 : rampe de 100 µV/s (plus que le pas de quantification), nulle à t = 0
    seg = SegmentExtrait(x, voies, float(fs), i_t0, 3.0, n, float(fs))
    pres = pd.DataFrame({"store_id": ["s1"], "presentation_id": ["p1"], "segment_id": ["g1"]})
    ecrire_cache(tmp_path / "cache.h5", {"g1": seg}, pres, n)
    cache = cp.Cache(tmp_path / "cache.h5", 0.1, lecture)
    try:
        clair = cache.segment("s1")
        plan = [
            {"rang": 1, "bloc": 1, "presentation_id": "p1", "store_id": "s1", "entrainement": False}
        ]
        relec.ecrire_paquet(
            tmp_path / "p.relec",
            "ABCD-EFGH-JKMN-PQRS",
            lecteur="L1",
            phase=1,
            version_app_attendue="0.0.0",
            plan=plan,
            config_lecture=lecture,
            n_total=cache.n_total,
            store_ids=["s1"],
            segment={"s1": clair}.__getitem__,
        )
    finally:
        cache.fermer()
    meta, donnees = relec.ouvrir_paquet(tmp_path / "p.relec", "ABCD-EFGH-JKMN-PQRS").segment("s1")
    k = relec.VOIES.index("T3")
    pas = meta["echelles_uV"][k]
    rampe = donnees[k] * pas
    assert np.all(np.diff(rampe) > 0)  # croissante : le temps n'est pas retourné
    i0 = meta["i_t0"]
    assert rampe[i0] == pytest.approx(0, abs=pas)  # t = 0 au début de la stimulation
    debut_affiche = i0 + round(lecture["fenetre_affichee_s"][0] * fs)
    assert i0 - debut_affiche == 40 * fs  # le marqueur tombe à 40 s de la fenêtre
    assert rampe[debut_affiche] == pytest.approx(-4000, abs=pas)
    assert rampe[0] == pytest.approx(-100 * i0 / fs, abs=pas)


def test_doublons_identiques_mais_chiffres_differemment(construits):
    """Deux présentations d'un même segment : signal identique, blocs chiffrés différents."""
    cle = pd.read_csv(construits["secret"] / "cle_segments.csv", keep_default_na=False)
    p1 = cle[cle["phase"] == 1]
    doubles = p1[p1.duplicated("segment_id", keep=False)].groupby("segment_id")["store_id"]
    a, b = next(iter(doubles))[1].tolist()[:2]
    mdp = _mots_de_passe(construits["secret"])
    nom = cp.nom_paquet("L1", 1)
    p = relec.ouvrir_paquet(construits["secret"] / "paquets" / nom, mdp[nom])
    np.testing.assert_array_equal(p.segment(a)[1], p.segment(b)[1])
    assert p.bloc_chiffre(p.index["blocs"][a]) != p.bloc_chiffre(p.index["blocs"][b])


def test_engagements_completes(construits):
    for phase in (1, 2):
        chemin = construits["engagements"] / f"phase{phase}.json"
        eng = json.loads(chemin.read_text(encoding="utf-8"))
        for lec in ("l1", "l2"):
            nom = cp.nom_paquet(lec.upper(), phase)
            assert eng["sha256"][f"paquet_{lec}"] == ps.sha256_fichier(
                construits["secret"] / "paquets" / nom
            )
        assert "horodatage" in eng
        assert vad.verifier_contenu(f"engagements/phase{phase}.json", chemin.read_bytes()) == []


def test_refus_si_paquets_existants(construits):
    assert _lancer(construits) == 2


def test_forcer_donne_de_nouveaux_mots_de_passe(prep, tmp_path):
    """Relance plus tard : aucun nouveau tirage ; clé, plans et caches repris tels quels."""
    d = _copie(prep, tmp_path)
    entrees = ["cle_segments.csv", "graine.txt", "journal_preparation.txt"] + [
        f"{f}_phase{ph}.{ext}"
        for ph in (1, 2)
        for f, ext in (("plan_L1", "csv"), ("plan_L2", "csv"), ("cache_signaux", "h5"))
    ]

    def empreintes():
        return {n: cp.sha256_fichier(d["secret"] / n) for n in entrees}

    def plans():
        mdp = _mots_de_passe(d["secret"])
        return {
            n: relec.ouvrir_paquet(d["secret"] / "paquets" / n, mdp[n]).index["plan"] for n in NOMS
        }

    def engagements_tirage():
        sortie = {}
        for ph in (1, 2):
            e = json.loads((d["engagements"] / f"phase{ph}.json").read_text(encoding="utf-8"))
            sortie[ph] = {k: v for k, v in e["sha256"].items() if not k.startswith("paquet_")}
        return sortie

    e0, t0 = empreintes(), engagements_tirage()
    assert _lancer(d) == 0
    avant, plans_avant = _mots_de_passe(d["secret"]), plans()
    assert _lancer(d) == 2  # sans --forcer : refus
    assert _lancer(d, "--forcer") == 0
    apres = _mots_de_passe(d["secret"])
    assert set(avant.values()).isdisjoint(apres.values())
    assert empreintes() == e0
    assert engagements_tirage() == t0
    assert plans() == plans_avant


@pytest.mark.parametrize(
    "fichier", ["cle_segments.csv", "plan_L2_phase1.csv", "cache_signaux_phase2.h5"]
)
def test_refus_si_entree_modifiee(prep, tmp_path, capsys, fichier):
    d = _copie(prep, tmp_path)
    with open(d["secret"] / fichier, "ab") as f:
        f.write(b"\n")
    assert _lancer(d) == 2
    texte = capsys.readouterr().err
    assert "refus" in texte and fichier in texte
    assert not (d["secret"] / "paquets").exists()
    assert not (d["secret"] / cp.NOM_MOTS_DE_PASSE).exists()


def test_refus_si_engagement_modifie(prep, tmp_path, capsys):
    d = _copie(prep, tmp_path)
    chemin = d["engagements"] / "phase1.json"
    eng = json.loads(chemin.read_text(encoding="utf-8"))
    eng["sha256"]["plan_l1"] = "0" * 64
    chemin.write_text(json.dumps(eng), encoding="utf-8")
    assert _lancer(d) == 2
    assert "plan_l1" in capsys.readouterr().err


def test_motifs_interdits():
    code_rc = "R" + "C" + "123"  # assemblé, pour ne pas écrire de code RC dans le dépôt
    assert cp.motifs_interdits(f'{{"x": "{code_rc}"}}') == ["code RC"]
    assert "date" in cp.motifs_interdits("2026-12-16")
    assert "heure" in cp.motifs_interdits("à 14:05")
    assert "nom de fichier EDF" in cp.motifs_interdits("abc.EDF")
    assert cp.motifs_interdits(json.dumps({"rang": 12, "bloc": 3, "store_id": "ab23cd45ef"})) == []


def test_config_lecture_lue_a_la_construction(construits):
    """version_app_attendue et config_lecture viennent de l'état du dépôt au moment de la
    construction (web/package.json et config_lecture.yaml), pas d'une copie figée."""
    from preparation.config import charger_lecture

    mdp = _mots_de_passe(construits["secret"])
    nom = cp.nom_paquet("L1", 1)
    p = relec.ouvrir_paquet(construits["secret"] / "paquets" / nom, mdp[nom])
    assert p.index["version_app_attendue"] == cp.version_app()
    assert p.index["config_lecture"] == charger_lecture()


def _config_modifiee(d: dict, **lecture) -> object:
    import dataclasses

    config = lire_config(d["config"])
    return dataclasses.replace(config, lecture={**config.lecture, **lecture})


def test_reconstruction_avec_reglages_d_affichage_modifies(prep, tmp_path):
    """Un réglage d'affichage changé après la préparation est accepté et embarqué."""
    d = _copie(prep, tmp_path)
    config = _config_modifiee(d, page_s={"defaut": 30, "alternatives": [10]})
    r = cp.construire(config, d["engagements"])
    assert r["ecarts"] == []
    mdp = _mots_de_passe(d["secret"])
    nom = cp.nom_paquet("L2", 2)
    p = relec.ouvrir_paquet(d["secret"] / "paquets" / nom, mdp[nom])
    assert p.index["config_lecture"]["page_s"]["defaut"] == 30


@pytest.mark.parametrize(
    "lecture",
    [
        {"fs_cible_Hz": 512},
        {"fenetre_affichee_s": [-60, 40]},
        {"fenetre_affichee_s": [-40, 60]},
        {"marge_filtre_s": 20},
    ],
)
def test_reglages_incompatibles_avec_le_cache_refuses(prep, tmp_path, lecture):
    d = _copie(prep, tmp_path)
    with pytest.raises(cp.ErreurPaquets, match="incompatible avec le cache"):
        cp.construire(_config_modifiee(d, **lecture), d["engagements"])
    assert not (d["secret"] / "paquets").exists()
    assert not (d["secret"] / cp.NOM_MOTS_DE_PASSE).exists()


def test_fenetre_plus_courte_acceptee(prep, tmp_path):
    d = _copie(prep, tmp_path)
    config = _config_modifiee(d, fenetre_affichee_s=[-30, 30])
    assert cp.construire(config, d["engagements"])["ecarts"] == []
    mdp = _mots_de_passe(d["secret"])
    nom = cp.nom_paquet("L1", 1)
    p = relec.ouvrir_paquet(d["secret"] / "paquets" / nom, mdp[nom])
    for _, meta, _ in p.segments():
        assert (meta["i_t0"], meta["n_utile"], meta["n_total"]) == (35 * 256, 70 * 256, 70 * 256)


def test_sel_sans_motif_interdit(monkeypatch):
    """Un sel dont la forme base64 (en clair dans l'en-tête) contient un motif interdit est
    tiré à nouveau."""
    import base64

    from preparation import relec

    debut = "P" + "T" + "5a"  # motif « code PT » au début de la forme base64
    mauvais = base64.b64decode(debut + "A" * 18 + "==")
    bon = base64.b64decode("ab5a" + "A" * 18 + "==")
    assert cp.motifs_interdits(base64.b64encode(mauvais).decode()) == ["code PT"]
    tirages = iter([mauvais, mauvais, bon])
    monkeypatch.setattr(relec.secrets, "token_bytes", lambda n: next(tirages))
    assert relec.nouveau_sel() == bon
    assert cp.MOTIFS_INTERDITS is relec.MOTIFS_INTERDITS
