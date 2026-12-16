"""Tests de bout en bout de preparation/preparer_segments.py sur la base EDF synthétique.

Paramètres du tirage : valeurs arbitraires de test, sans rapport avec le protocole.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import h5py
import pandas as pd
import pytest
import yaml

from outils import verifier_absence_donnees as vad
from preparation import preparer_segments as ps
from preparation.config import lire_config
from preparation.tirage import ErreurTirage, tirer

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
MOTIF_DATE = re.compile(r"\b(19|20)\d\d-\d\d-\d\d\b")


def _config(base: dict, tmp: Path, graine: int | None = GRAINE_TEST) -> Path:
    cfg = yaml.safe_load(Path(base["config_local"]).read_text(encoding="utf-8"))
    cfg.update(PARAMS_TEST)
    cfg["dossier_secret"] = str(tmp / "secret")
    (tmp / "secret").mkdir(exist_ok=True)
    if graine is not None:
        (tmp / "secret" / "graine.txt").write_text(f"{graine:032x}\n", encoding="ascii")
    chemin = tmp / "config_local.yaml"
    chemin.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return chemin


def _graine_faisable(chemin_config: Path) -> int:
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


@pytest.fixture(scope="module")
def preparation(base_synthetique, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("prep")
    chemin = _config(base_synthetique, tmp, graine=None)
    graine = _graine_faisable(chemin)
    (tmp / "secret" / "graine.txt").write_text(f"{graine:032x}\n", encoding="ascii")
    engagements = tmp / "engagements"
    engagements.mkdir()
    code = ps.main(["--config", str(chemin), "--dossier-engagements", str(engagements)])
    return {"code": code, "tmp": tmp, "secret": tmp / "secret", "engagements": engagements,
            "config": chemin, "graine": graine}  # fmt: skip


# --------------------------------------------------------------------------
# --verifier


def test_verifier_sortie_sure(base_synthetique, capsys):
    code = ps.main(["--verifier", "--config", base_synthetique["config_local"]])
    sortie = capsys.readouterr()
    texte = sortie.out + sortie.err
    assert code == 0, texte
    for motif in vad.MOTIFS_CODES_TEXTE:
        assert not re.search(motif, texte), "code patient dans la sortie de --verifier"
    assert not MOTIF_DATE.search(texte)
    assert ".edf" not in texte.lower()
    for e in base_synthetique["eeg"]:
        assert e["eeg"] not in texte
    for attendu in ("1. Fichiers et colonnes", "4. Éligibilité", "annotation_affichee", "256 Hz",
                    "EDF inclus avec Fz", "min de fin − onset_s", "5. Paramètres du tirage",
                    "  conformes"):  # fmt: skip
        assert attendu in texte
    assert "6. " not in texte


def test_verifier_signale_la_configuration(base_synthetique, tmp_path, capsys):
    cfg = yaml.safe_load(Path(base_synthetique["config_local"]).read_text(encoding="utf-8"))
    cfg["phase2"]["n_par_patient"] = "patient"
    cfg["taille_bloc"] = None
    p = tmp_path / "config_local.yaml"
    p.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    code = ps.main(["--verifier", "--config", str(p)])
    texte = capsys.readouterr().out
    assert code == 1
    assert "2 erreur(s)" in texte and "n_par_patient" in texte and "taille_bloc" in texte
    assert "À CORRIGER" in texte


def test_verifier_sans_texte_des_annotations(base_synthetique, capsys):
    """Le texte des annotations (description) n'apparaît jamais dans --verifier."""
    from preparation.entrees import CLASSES_STIMULATION, chemin_table

    ps.main(["--verifier", "--config", base_synthetique["config_local"]])
    texte = capsys.readouterr().out
    inv = pd.read_csv(chemin_table(Path(base_synthetique["racine_pipeline"]), "inventaire"))
    descriptions = {
        d
        for d in inv["description"].dropna().astype(str)
        if len(d) >= 5 and d.lower() not in CLASSES_STIMULATION
    }
    assert descriptions
    for d in descriptions:
        assert d not in texte


def test_verifier_colonne_manquante(base_synthetique, tmp_path, capsys):
    racine = tmp_path / "pipeline"
    shutil.copytree(base_synthetique["racine_pipeline"], racine)
    from preparation.entrees import chemin_table

    chemin = chemin_table(racine, "episodes")
    pd.read_csv(chemin).drop(columns=["evenement"]).to_csv(chemin, index=False)
    cfg = yaml.safe_load(Path(base_synthetique["config_local"]).read_text(encoding="utf-8"))
    cfg["racine_pipeline"] = str(racine)
    p = tmp_path / "config_local.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    code = ps.main(["--verifier", "--config", str(p)])
    texte = capsys.readouterr().out
    assert code == 1
    assert "COLONNES ATTENDUES MANQUANTES : evenement" in texte
    assert "Arrêt" in texte


def test_verifier_config_absente(tmp_path):
    assert ps.main(["--verifier", "--config", str(tmp_path / "absent.yaml")]) == 2


# --------------------------------------------------------------------------
# Préparation complète


def test_preparation_conforme(preparation):
    assert preparation["code"] == 0
    secret = preparation["secret"]
    for nom in ("cle_segments.csv", "rapport_preparation.md", "journal_preparation.txt",
                "plan_L1_phase1.csv", "plan_L2_phase1.csv", "plan_L1_phase2.csv",
                "plan_L2_phase2.csv", "cache_signaux_phase1.h5", "cache_signaux_phase2.h5",
                "graine.txt", "sel_engagement.txt"):  # fmt: skip
        assert (secret / nom).is_file(), nom
    for fig in ("voisins.png", "durees.png", "q.png", "blocs.png"):
        assert (secret / "rapport_figures" / fig).is_file()
    rapport = (secret / "rapport_preparation.md").read_text(encoding="utf-8")
    assert "aucun écart" in rapport.lower() or "conformes" in rapport.lower()


def test_graine_lue_dans_le_dossier_secret(preparation):
    graine = int((preparation["secret"] / "graine.txt").read_text().strip(), 16)
    assert graine == preparation["graine"]
    cle = pd.read_csv(preparation["secret"] / "cle_segments.csv", keep_default_na=False)
    cfg = lire_config(preparation["config"])
    from preparation.entrees import construire_candidats, lire_tables

    el = construire_candidats(lire_tables(cfg.racine_pipeline), cfg.dossier_edf).eligibles
    refait = tirer(el, cfg, graine).cle
    assert list(refait["presentation_id"]) == list(cle["presentation_id"])


def test_engagements_valides(preparation):
    eng = preparation["engagements"]
    fichiers = sorted(p.name for p in eng.iterdir())
    assert fichiers == ["phase1.json", "phase2.json"]
    secret = preparation["secret"]
    for nom in fichiers:
        contenu = (eng / nom).read_bytes()
        assert vad.verifier_contenu(f"engagements/{nom}", contenu) == []
        d = json.loads(contenu)
        assert d["sha256"]["cle_segments"] == ps.sha256_fichier(secret / "cle_segments.csv")
        graine, sel = ps.lire_ou_creer_graine(secret)
        assert d["sha256"]["graine_salee"] == ps.engagement_graine(graine, sel)
        phase = d["phase"]
        assert d["sha256"]["plan_l1"] == ps.sha256_fichier(secret / f"plan_L1_phase{phase}.csv")
    # La graine elle-même n'apparaît nulle part dans les engagements.
    g = (secret / "graine.txt").read_text().strip()
    assert all(g not in (eng / n).read_text() for n in fichiers)


def test_plans_sans_information(preparation):
    """Les plans (distribués avec les paquets en J3) ne contiennent ni catégorie,
    ni EEG, ni instant, ni code patient."""
    for p in preparation["secret"].glob("plan_*.csv"):
        plan = pd.read_csv(p)
        assert list(plan.columns) == ["rang", "bloc", "presentation_id", "store_id",
                                      "entrainement"]  # fmt: skip
        assert vad.verifier_contenu("plan.txt", p.read_bytes()) == []


def test_caches_sans_information(preparation):
    cle = pd.read_csv(preparation["secret"] / "cle_segments.csv", keep_default_na=False)
    for phase in (1, 2):
        chemin = preparation["secret"] / f"cache_signaux_phase{phase}.h5"
        noms = []
        with h5py.File(chemin, "r") as f:
            f.visit(noms.append)
            attrs = {k: str(v) for k, v in f.attrs.items()}
        assert set(attrs) == {"fs", "n_total"}
        segs = set(cle.loc[cle["phase"] == phase, "segment_id"])
        for n in noms:
            feuille = n.split("/")[-1]
            assert feuille in segs | {"segments", "presentations", "store_id",
                                      "presentation_id", "segment_id"}  # fmt: skip
        # Métadonnées textuelles seulement : le signal binaire contient par hasard
        # des suites d'octets qui ressemblent à un code (faux positifs).
        textes = list(noms) + list(attrs.values())
        with h5py.File(chemin, "r") as f:
            for _, d in f["segments"].items():
                textes += [str(v) for v in d.attrs["voies"]] + [str(dict(d.attrs))]
            for col in ("store_id", "presentation_id", "segment_id"):
                textes += [v.decode() for v in f["presentations"][col][()]]
        texte = "\n".join(textes)
        assert vad.verifier_contenu("cache_meta.txt", texte.encode()) == []
        for eeg in cle["eeg"].unique():
            assert eeg not in texte and eeg.encode() not in chemin.read_bytes()


def test_refus_sans_forcer(preparation):
    cfg = lire_config(preparation["config"])
    with pytest.raises(ErreurTirage, match="existe déjà"):
        ps.preparer(cfg, preparation["engagements"], forcer=False)
    assert ps.main(["--config", str(preparation["config"]),
                    "--dossier-engagements", str(preparation["engagements"])]) == 2  # fmt: skip


def test_dossier_engagements_par_defaut_dans_le_depot():
    assert ps.RACINE_DEPOT / "engagements" == Path(ps.__file__).resolve().parents[1] / "engagements"


def _base_epochs_deplaces(base: dict, tmp: Path) -> tuple[Path, Path]:
    """Copie du pipeline où les fichiers epochs sont rangés dans un autre sous-dossier."""
    racine = tmp / "pipeline"
    shutil.copytree(base["racine_pipeline"], racine)
    (racine / "epochs").rename(racine / "sorties_epochs")
    cfg = yaml.safe_load(Path(base["config_local"]).read_text(encoding="utf-8"))
    cfg["racine_pipeline"] = str(racine)
    p = tmp / "config_local.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return p, racine / "sorties_epochs"


def test_verifier_trouve_les_epochs_ailleurs(base_synthetique, tmp_path, capsys):
    p, _ = _base_epochs_deplaces(base_synthetique, tmp_path)
    assert ps.main(["--verifier", "--config", str(p)]) == 1
    texte = capsys.readouterr().out
    assert "epochs/appel_10s_metadata.xlsx : FICHIER MANQUANT" in texte
    assert "trouvé ailleurs sous racine_pipeline : sorties_epochs/appel_10s_metadata" in texte
    assert str(tmp_path) not in texte  # chemins relatifs seulement


def test_dossier_epochs_configurable(base_synthetique, tmp_path, capsys):
    p, epochs = _base_epochs_deplaces(base_synthetique, tmp_path)
    cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
    cfg["dossier_epochs"] = str(epochs)
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    assert ps.main(["--verifier", "--config", str(p)]) == 0
    texte = capsys.readouterr().out
    assert "(dossier_epochs)/appel_10s_metadata.xlsx" in texte
    assert lire_config(p).dossier_epochs == epochs


def test_verifier_edf_illisible_compte_sans_nom(base_synthetique, tmp_path, capsys):
    dossier = tmp_path / "edf"
    shutil.copytree(base_synthetique["dossier_edf"], dossier)
    inclus = [e for e in base_synthetique["eeg"] if e["inclus"]][0]["eeg"]
    (dossier / f"{inclus}.edf").write_bytes(b"pas un EDF" * 10)
    cfg = yaml.safe_load(Path(base_synthetique["config_local"]).read_text(encoding="utf-8"))
    cfg["dossier_edf"] = str(dossier)
    p = tmp_path / "config_local.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    assert ps.main(["--verifier", "--config", str(p)]) == 0
    texte = capsys.readouterr().out
    assert "EDF illisibles : 1  <-- À VÉRIFIER" in texte
    assert inclus not in texte


def test_erreur_inattendue_masquee():
    code = "R" + "C" + "123"
    try:
        raise RuntimeError(
            f"échec sur C:\\donnees\\{code}_x.edf et /home/u/{code}.edf : octet 0xe9"
        )
    except RuntimeError as e:
        texte = ps._erreur_inattendue(e)
    assert code not in texte and ".edf" not in texte and "donnees" not in texte
    assert "RuntimeError" in texte and "octet 0xe9" in texte
    assert "tests/test_preparer_segments.py" in texte
