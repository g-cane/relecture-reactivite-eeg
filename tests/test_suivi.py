"""Scripts du § 7 : suivi.py, discordances.py et lever_aveugle.py.

Paquets construits par le vrai chemin de préparation (outils/generer_paquet_aveugle.py),
exports simulés au format de l'application (outils/exports_synthetiques.py). Les
réponses sont choisies pour que les discordances attendues soient connues : sur des
premières présentations (retenues), sur une seconde présentation de doublon et sur
une ancre de phase 2 (écartées).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from outils import exports_synthetiques as es
from outils import generer_paquet_aveugle as gpa
from outils import verifier_absence_donnees as vad
from preparation import relec
from preparation.config import RACINE_DEPOT, lire_config
from suivi import discordances as disc
from suivi import lever_aveugle as lev
from suivi import suivi as sv
from suivi.exports import charger, regrouper


@pytest.fixture(scope="module")
def etude(tmp_path_factory) -> dict:
    racine = tmp_path_factory.mktemp("etude")
    verite = gpa.generer(racine)
    secret = Path(verite["dossier_secret"])
    cle = pd.read_csv(secret / "cle_segments.csv", dtype=str, keep_default_na=False)
    return {"racine": racine, "verite": verite, "secret": secret, "cle": cle}


def _copie(etude: dict, tmp: Path) -> dict:
    """Copie indépendante (secret, engagements, configuration) pour un test qui écrit."""
    shutil.copytree(etude["racine"] / "secret", tmp / "secret")
    shutil.copytree(etude["racine"] / "engagements", tmp / "engagements")
    txt = (etude["racine"] / "config_local.yaml").read_text(encoding="utf-8")
    (tmp / "config_local.yaml").write_text(
        txt.replace(str(etude["racine"] / "secret"), str(tmp / "secret")), encoding="utf-8"
    )
    mdp = dict(
        ligne.split()
        for ligne in (tmp / "secret" / "mots_de_passe.txt").read_text("ascii").splitlines()
    )
    return {
        "racine": tmp,
        "secret": tmp / "secret",
        "engagements": tmp / "engagements",
        "config": tmp / "config_local.yaml",
        "mdp": mdp,
        "cle": etude["cle"],
        "exports": tmp / "exports",
    }


def _scenario(cle: pd.DataFrame, phase: int) -> dict:
    """Segments rendus discordants (premières présentations), doublon et ancre pièges."""
    c = cle[(cle["phase"] == str(phase)) & (cle["categorie"] != "entrainement")]
    premieres = c[c["doublon_de"] == ""]
    secondes = c[(c["doublon_de"] != "") & (c["ancre_phase1"].isin(["", "False", "0"]))]
    ancres = c[~c["ancre_phase1"].isin(["", "False", "0"])]
    avec_doublon = set(secondes["segment_id"])
    # Discordances retenues : deux segments sans doublon et un segment avec doublon.
    sans = sorted(set(premieres["segment_id"]) - avec_doublon)[:2]
    avec = sorted(avec_doublon)
    discordants = set(sans) | {avec[0]}
    piege_doublon = avec[1]  # L2 diverge sur la seconde présentation seulement
    piege_ancre = sorted(ancres["segment_id"])[0] if len(ancres) else None
    return {
        "discordants": discordants,
        "piege_doublon": piege_doublon,
        "piege_ancre": piege_ancre,
        "seg_de": dict(zip(c["presentation_id"], c["segment_id"], strict=True)),
        "seconde": set(secondes["presentation_id"]),
        "ancre": set(ancres["presentation_id"]),
    }


def _reponses(sc: dict, lecteur: str):
    def rep(ligne: dict) -> str:
        if lecteur == "L1" or ligne["entrainement"]:
            return "oui"
        pid = ligne["presentation_id"]
        seg = sc["seg_de"][pid]
        if pid in sc["ancre"]:
            return "non"
        if pid in sc["seconde"]:
            return "non" if seg == sc["piege_doublon"] else "oui"
        if seg in sc["discordants"]:
            return "ininterpretable" if seg == min(sc["discordants"]) else "non"
        return "oui"

    return rep


def _lire(d: dict, lecteur: str, phase: int, jusqu_au_rang: int | None = None) -> list[Path]:
    nom = f"paquet_{lecteur}_phase{phase}.relec"
    sc = _scenario(d["cle"], phase)
    exports = es.simuler_lecture(
        d["secret"] / "paquets" / nom, d["mdp"][nom], _reponses(sc, lecteur), jusqu_au_rang
    )
    return es.ecrire(d["exports"] / f"{lecteur}_{phase}", exports)


def _discordances(d: dict, phase: int, *extra: str) -> int:
    return disc.main(
        [
            str(d["exports"]),
            "--phase",
            str(phase),
            "--config",
            str(d["config"]),
            "--dossier-engagements",
            str(d["engagements"]),
            *extra,
        ]
    )


def _exports(d: dict) -> list[Path]:
    return sorted(d["exports"].rglob("export_*.json"))


def _lever(d: dict, phase: int, *extra: str) -> int:
    return lev.main(
        [
            *map(str, _exports(d)),
            "--phase",
            str(phase),
            "--config",
            str(d["config"]),
            "--dossier-engagements",
            str(d["engagements"]),
            *extra,
        ]
    )


def _mdp(d: dict) -> dict[str, str]:
    return dict(
        ligne.split()
        for ligne in (d["secret"] / "mots_de_passe.txt").read_text("ascii").splitlines()
    )


def _git_commit(racine: Path, fichier: Path) -> None:
    g = [
        "git",
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "-C",
        str(racine),
    ]
    if not (racine / ".git").exists():
        subprocess.run([*g, "init", "-q"], check=True)
    subprocess.run([*g, "add", str(fichier.relative_to(racine))], check=True)
    subprocess.run([*g, "commit", "-q", "-m", "verrou"], check=True)


# --------------------------------------------------------------------------
# suivi.py


def test_suivi_progression(etude, tmp_path, capsys):
    d = _copie(etude, tmp_path)
    _lire(d, "L1", 1)
    _lire(d, "L2", 1, jusqu_au_rang=10)
    sortie = tmp_path / "suivi.html"
    assert (
        sv.main([str(d["exports"] / "L1_1"), str(d["exports"] / "L2_1"), "--sortie", str(sortie)])
        == 0
    )
    page = sortie.read_text(encoding="utf-8")
    assert page.count("<b>terminé</b>") == 1
    assert page.count('class="ok">intègre') == 2
    assert "Ininterprétable" in page and "Artefacts" in page
    # Aucune requête : la page n'appelle aucune ressource.
    assert "http" not in page.replace("http-equiv", "")
    # Sans levée d'aveugle : rien de la clé (catégories, segments, EEG, patients).
    interdits = etude["verite"]["interdits"]
    for v in interdits["valeurs"]:
        assert v not in page
    for mot in ("appel", "clap", "pince", "fantome", "fantôme", "doublon", "ancre"):
        assert mot not in page.lower()
    out = capsys.readouterr().out
    assert "L1 phase 1" in out and ", terminé" in out
    # Fenêtre affichée : dans les exports simulés, seuls les rangs multiples de 3 sont
    # validés après une seule page de 10 s (5 s après le marqueur).
    assert "Fenêtre affichée" in page
    lu = {x.lecteur: x for x in regrouper(charger([d["exports"] / "L1_1"]))[0]}["L1"]
    etude_l1 = [r for r in lu.reponses if not r["entrainement"]]
    brefs = [r for r in etude_l1 if r["rang"] % 3 == 0]
    assert brefs and all(r["vu_apres_s"] == 5.0 for r in brefs)
    assert all(r["vu_apres_s"] == 40.0 for r in etude_l1 if r["rang"] % 3 != 0)
    n, nb = len(etude_l1), len(brefs)
    assert f"{n - nb}/{n} réponse(s) avec ≥ 39 s après le marqueur ; {nb} validée(s)" in out
    for r in brefs:
        assert f"bloc {r['bloc']}, rang {r['rang']} : 5 s après, 5 s avant" in out
        assert f"bloc {r['bloc']}, rang {r['rang']} : 5 s après" in page


def test_suivi_signale_une_alteration(etude, tmp_path, capsys):
    d = _copie(etude, tmp_path)
    chemins = _lire(d, "L1", 1)
    x = json.loads(chemins[-1].read_text("utf-8"))
    x["reponses"][0]["reponse"] = "non"
    chemins[-1].write_text(json.dumps(x), encoding="utf-8")
    assert sv.main([str(d["exports"] / "L1_1"), "--sortie", str(tmp_path / "s.html")]) == 1
    assert "ERREUR" in (tmp_path / "s.html").read_text("utf-8")
    assert "erreur" in capsys.readouterr().out


def test_suivi_refuse_d_ecrire_dans_le_depot(etude, tmp_path):
    d = _copie(etude, tmp_path)
    _lire(d, "L1", 1, jusqu_au_rang=3)
    assert sv.main([str(d["exports"]), "--sortie", str(RACINE_DEPOT / "suivi.html")]) == 2
    assert not (RACINE_DEPOT / "suivi.html").exists()


# --------------------------------------------------------------------------
# discordances.py


def test_discordances_et_paquet_cons(etude, tmp_path, capsys):
    d = _copie(etude, tmp_path)
    _lire(d, "L1", 1)
    _lire(d, "L2", 1)
    assert _discordances(d, 1) == 0
    out = capsys.readouterr().out
    sc = _scenario(d["cle"], 1)
    plan = pd.read_csv(d["secret"] / "plan_CONS_phase1.csv", dtype=str, keep_default_na=False)
    # Exactement les premières présentations divergentes ; ni le doublon piège.
    assert set(plan["segment_id"]) == sc["discordants"]
    assert sc["piege_doublon"] not in set(plan["segment_id"])
    mdp = _mdp(d)
    nom = "paquet_CONS_phase1.relec"
    assert mdp[nom] not in out and nom in out
    p = relec.ouvrir_paquet(d["secret"] / "paquets" / nom, mdp[nom])
    assert p.index["lecteur"] == "CONS" and p.index["phase"] == 1
    assert [x["store_id"] for x in p.index["plan"]] == list(plan["store_id"])
    # Nouveaux identifiants, jamais vus dans les paquets de la phase.
    anciens = set(d["cle"]["store_id"]) | set(d["cle"]["presentation_id"])
    assert anciens.isdisjoint(set(plan["store_id"]) | set(plan["presentation_id"]))
    # Même taille de bloc que les paquets des relecteurs ; signal identique.
    ref = relec.ouvrir_paquet(
        d["secret"] / "paquets" / "paquet_L1_phase1.relec", mdp["paquet_L1_phase1.relec"]
    )
    assert p.entete["taille_bloc_chiffre"] == ref.entete["taille_bloc_chiffre"]
    store_de = dict(zip(d["cle"]["segment_id"], d["cle"]["store_id"], strict=False))
    for sid, seg in zip(plan["store_id"], plan["segment_id"], strict=True):
        meta, x = p.segment(sid)
        meta_ref, x_ref = ref.segment(store_de[seg])
        np.testing.assert_array_equal(x, x_ref)
        assert {k: v for k, v in meta.items() if k != "store_id"} == {
            k: v for k, v in meta_ref.items() if k != "store_id"
        }
    # Rien de la clé dans le paquet de consensus ; ordre des blocs : celui des blocs.
    assert sorted(p.index["blocs"]) == list(p.index["blocs"])
    journal = (d["secret"] / "journal_consensus_phase1.txt").read_text("utf-8")
    assert f"segments en discordance : {len(sc['discordants'])}" in journal
    # Pas d'écrasement sans --forcer ; --forcer donne de nouveaux identifiants.
    assert _discordances(d, 1) == 2
    assert "existe déjà" in capsys.readouterr().err
    assert _discordances(d, 1, "--forcer") == 0
    plan2 = pd.read_csv(d["secret"] / "plan_CONS_phase1.csv", dtype=str)
    assert set(plan2["segment_id"]) == sc["discordants"]
    assert set(plan2["store_id"]).isdisjoint(plan["store_id"])
    assert sum(1 for k in _mdp(d) if k == nom) == 1


def test_discordances_phase2_ecarte_les_ancres(etude, tmp_path):
    d = _copie(etude, tmp_path)
    sc = _scenario(d["cle"], 2)
    assert sc["piege_ancre"] is not None
    _lire(d, "L1", 2)
    _lire(d, "L2", 2)
    assert _discordances(d, 2) == 0
    plan = pd.read_csv(d["secret"] / "plan_CONS_phase2.csv", dtype=str)
    assert set(plan["segment_id"]) == sc["discordants"]
    assert sc["piege_ancre"] not in set(plan["segment_id"])


def test_discordances_refusees(etude, tmp_path, capsys):
    d = _copie(etude, tmp_path)
    _lire(d, "L1", 1)
    _lire(d, "L2", 1, jusqu_au_rang=12)
    assert _discordances(d, 1) == 2
    assert "incomplète" in capsys.readouterr().err
    # Exports d'un autre paquet : L2 de la phase 2 ne compte pas pour la phase 1.
    shutil.rmtree(d["exports"] / "L2_1")
    _lire(d, "L2", 2)
    assert _discordances(d, 1) == 2
    assert "aucun export du paquet attendu" in capsys.readouterr().err
    # Export altéré.
    shutil.rmtree(d["exports"] / "L2_2")
    chemins = _lire(d, "L2", 1)
    x = json.loads(chemins[-1].read_text("utf-8"))
    x["journal"][3]["details"]["rang"] = 99
    chemins[-1].write_text(json.dumps(x), encoding="utf-8")
    assert _discordances(d, 1) == 2
    assert "non intègres" in capsys.readouterr().err
    assert not (d["secret"] / "paquets" / "paquet_CONS_phase1.relec").exists()


def test_aucune_discordance(etude, tmp_path, capsys):
    d = _copie(etude, tmp_path)
    for lecteur in ("L1", "L2"):
        nom = f"paquet_{lecteur}_phase1.relec"
        es.ecrire(
            d["exports"] / lecteur,
            es.simuler_lecture(d["secret"] / "paquets" / nom, d["mdp"][nom], lambda _ligne: "oui"),
        )
    assert _discordances(d, 1) == 0
    assert "aucune discordance" in capsys.readouterr().out
    assert len(pd.read_csv(d["secret"] / "plan_CONS_phase1.csv")) == 0
    assert not (d["secret"] / "paquets" / "paquet_CONS_phase1.relec").exists()


# --------------------------------------------------------------------------
# lever_aveugle.py


def test_levee_complete(etude, tmp_path, capsys):
    d = _copie(etude, tmp_path)
    _lire(d, "L1", 1)
    _lire(d, "L2", 1)
    assert _discordances(d, 1) == 0
    # Sans l'export du consensus : refus (incomplet).
    assert _lever(d, 1) == 2
    assert "CONS : aucun export" in capsys.readouterr().err
    nom = "paquet_CONS_phase1.relec"
    cons = es.simuler_lecture(d["secret"] / "paquets" / nom, _mdp(d)[nom], lambda _ligne: "oui")
    es.ecrire(d["exports"] / "CONS", cons)

    # 1. Verrou : écrit, accepté par le garde-fou, et rien d'autre.
    assert _lever(d, 1) == 0
    verrou = d["engagements"] / "verrou_phase1.json"
    assert vad.verifier_engagement("engagements/verrou_phase1.json", verrou.read_bytes()) == []
    contenu = json.loads(verrou.read_text("utf-8"))
    assert set(contenu["sha256"]) == {
        f"{x}_{k}" for x in ("paquet", "export", "tete") for k in ("l1", "l2", "cons")
    }
    assert not (d["secret"] / "consensus_phase1.csv").exists()
    assert "Committez" in capsys.readouterr().out

    # 2. Verrou non committé : refus.
    assert _lever(d, 1) == 2
    assert "pas committé" in capsys.readouterr().err
    _git_commit(d["racine"], verrou)

    # 3. Fusion.
    assert _lever(d, 1) == 0
    sc = _scenario(d["cle"], 1)
    c = pd.read_csv(d["secret"] / "consensus_phase1.csv", dtype=str, keep_default_na=False)
    cle1 = d["cle"][(d["cle"]["phase"] == "1") & (d["cle"]["categorie"] != "entrainement")]
    assert set(c["segment_id"]) == set(cle1["segment_id"])
    assert len(c) == cle1["segment_id"].nunique()
    disc_ = c[c["segment_id"].isin(sc["discordants"])]
    assert (disc_["origine"] == "consensus").all() and (disc_["finale"] == "oui").all()
    assert (disc_["l1"] == "oui").all() and (disc_["l2"] != "oui").all()
    autres = c[~c["segment_id"].isin(sc["discordants"])]
    assert (autres["origine"] == "accord").all() and (autres["finale"] == "oui").all()
    assert {"categorie", "eeg", "pid"} <= set(c.columns)
    r = pd.read_csv(d["secret"] / "releve_phase1.csv", dtype=str, keep_default_na=False)
    assert len(r) == (d["cle"]["phase"] == "1").sum()
    piege = r[(r["segment_id"] == sc["piege_doublon"]) & (r["doublon_de"] != "")]
    assert (piege["l2_reponse"] == "non").all() and (piege["l1_reponse"] == "oui").all()
    long = pd.read_csv(d["secret"] / "releve_long_phase1.csv", dtype=str, keep_default_na=False)
    n1 = (d["cle"]["phase"] == "1").sum()
    assert long["lecteur"].value_counts().to_dict() == {
        "L1": n1,
        "L2": n1,
        "CONS": len(sc["discordants"]),
    }
    assert list(long.columns[:4]) == ["lecteur", "presentation_id", "store_id", "rang"]
    assert {"t_affichage_ms", "duree_active_ms", "categorie", "segment_id"} <= set(long.columns)
    for lecteur in ("L1", "L2"):
        x = long[long["lecteur"] == lecteur]
        bref = x["rang"].astype(int) % 3 == 0
        assert (x.loc[bref, "vu_apres_s"] == "5.0").all()
        assert (x.loc[~bref, "vu_apres_s"] == "40.0").all()
        assert (x["vu_avant_s"] == "5.0").all() and (x["n_sessions"] == "1").all()
    assert {"l1_vu_avant_s", "l1_vu_apres_s", "l2_vu_apres_s", "l2_n_sessions"} <= set(r.columns)
    lc = long[long["lecteur"] == "CONS"]
    assert set(lc["segment_id"]) == sc["discordants"] and (lc["reponse"] == "oui").all()
    assert (lc["categorie"] != "").all() and (lc["doublon_de"] == "").all()
    assert set(lc["presentation_id"]).isdisjoint(d["cle"]["presentation_id"])
    l2 = long[(long["lecteur"] == "L2") & (long["segment_id"] == sc["piege_doublon"])]
    assert sorted(l2["reponse"]) == ["non", "oui"]
    out = capsys.readouterr().out
    assert f"consensus : {len(sc['discordants'])}" in out
    assert "partiel : non" in (d["secret"] / "journal_levee_phase1.txt").read_text("utf-8")

    # 4. Un export changé après le verrou : refus.
    dernier = sorted((d["exports"] / "CONS").glob("export_*.json"))[-1]
    x = json.loads(dernier.read_text("utf-8"))
    x["exporte_le"] = "2026-12-17T00:00:00Z"
    dernier.write_text(json.dumps(x), encoding="utf-8")
    assert _lever(d, 1) == 2
    assert "ne correspond pas" in capsys.readouterr().err


def test_levee_partielle_consignee(etude, tmp_path, capsys):
    d = _copie(etude, tmp_path)
    _lire(d, "L1", 2)
    _lire(d, "L2", 2)
    assert _discordances(d, 2) == 0
    assert _lever(d, 2) == 2
    assert _lever(d, 2, "--partiel") == 0
    assert "PARTIEL : CONS : aucun export" in capsys.readouterr().out
    contenu = json.loads((d["engagements"] / "verrou_phase2.json").read_text("utf-8"))
    assert "export_cons" not in contenu["sha256"] and "paquet_cons" in contenu["sha256"]
    journal = (d["secret"] / "journal_levee_phase2.txt").read_text("utf-8")
    assert "partiel : oui" in journal and "CONS : aucun export" in journal
    _git_commit(d["racine"], d["engagements"] / "verrou_phase2.json")
    assert _lever(d, 2, "--partiel") == 0
    c = pd.read_csv(d["secret"] / "consensus_phase2.csv", dtype=str, keep_default_na=False)
    sc = _scenario(d["cle"], 2)
    manquantes = c[c["origine"] == "manquante"]
    assert set(manquantes["segment_id"]) == sc["discordants"]
    assert (manquantes["finale"] == "").all()
    # Les ancres ne sont pas des segments uniques de la phase 2.
    assert sc["piege_ancre"] not in set(c["segment_id"])


def test_levee_refuse_une_chaine_alteree_meme_partielle(etude, tmp_path, capsys):
    d = _copie(etude, tmp_path)
    _lire(d, "L1", 1)
    chemins = _lire(d, "L2", 1)
    assert _discordances(d, 1) == 0
    x = json.loads(chemins[-1].read_text("utf-8"))
    x["reponses"][-1]["artefact"] = not x["reponses"][-1]["artefact"]
    chemins[-1].write_text(json.dumps(x), encoding="utf-8")
    assert _lever(d, 1, "--partiel") == 2
    assert "non intègres" in capsys.readouterr().err
    assert not (d["engagements"] / "verrou_phase1.json").exists()


def test_lectures_regroupees(etude, tmp_path):
    d = _copie(etude, tmp_path)
    _lire(d, "L1", 1, jusqu_au_rang=20)
    lectures, illisibles = regrouper(charger([d["exports"] / "L1_1"]))
    assert illisibles == [] and len(lectures) == 1
    x = lectures[0]
    assert x.integre and not x.complet and len(x.reponses) == 20
    assert x.blocs_termines and x.final.contenu["n_entrees"] == max(
        e.contenu["n_entrees"] for e in x.exports
    )


def test_scripts_lancables_en_ligne_de_commande():
    for script in ("suivi.py", "discordances.py", "lever_aveugle.py", "portion.py"):
        r = subprocess.run(
            [sys.executable, str(RACINE_DEPOT / "suivi" / script), "--help"],
            cwd=RACINE_DEPOT,
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, r.stderr
        assert "usage" in r.stdout


def test_config_lue(etude, tmp_path):
    d = _copie(etude, tmp_path)
    assert lire_config(d["config"]).dossier_secret == d["secret"]
