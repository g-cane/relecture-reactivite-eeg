"""Portion de la fenêtre réellement affichée (suivi/portion.py), sur des journaux
synthétiques : nouveau format (``debut_ms`` partout) et ancien format (règles de
navigation), changement de longueur de page, clic sur la frise, reprise."""

from __future__ import annotations

import pytest

from suivi.exports import ExportLu, Lecture
from suivi.portion import Fenetre, pages_affichees, portions

F = Fenetre(-40.0, 40.0, 10.0)


class J:
    """Journal minimal : seules comptent les clés lues par portion.py."""

    def __init__(self) -> None:
        self.entrees: list[dict] = []
        self.session = "a"

    def __call__(self, type_: str, **details) -> J:
        self.entrees.append({"session": self.session, "type": type_, "details": details})
        return self

    def nouvelle_session(self, nom: str) -> J:
        self.session = nom
        return self("ouverture")


def test_fenetre_lue_dans_la_config():
    f = Fenetre.depuis_config()
    assert (f.debut_s, f.fin_s, f.page_defaut_s) == (-40.0, 40.0, 10.0)
    assert f.centre(10) == -5 and f.centre(30) == -15
    assert f.borner(35, 10) == 30 and f.borner(-50, 30) == -40 and f.borner(20, 30) == 10


def test_une_seule_page_a_l_ouverture():
    j = J()("affichage", rang=1, debut_ms=-5000, page_s=10)("validation", reponse={"rang": 1})
    assert portions(j.entrees, F) == {1: {"vu_avant_s": 5.0, "vu_apres_s": 5.0}}


def test_parcours_complet_page_par_page():
    j = J()("affichage", rang=1, debut_ms=-5000, page_s=10)
    for debut in (5000, 15000, 25000, 30000):
        j("navigation", rang=1, action="page_suivante", debut_ms=debut)
    for debut in (20000, 10000, 0, -10000, -20000, -30000, -40000):
        j("navigation", rang=1, action="page_precedente", debut_ms=debut)
    assert portions(j.entrees, F)[1] == {"vu_avant_s": 40.0, "vu_apres_s": 40.0}


def test_clic_sur_la_frise_et_demi_page():
    j = J()("affichage", rang=1, debut_ms=-5000, page_s=10)
    j("navigation", rang=1, action="frise", debut_ms=22500)  # page [22,5 ; 32,5]
    j("navigation", rang=1, action="demi_page", debut_ms=27500)  # page [27,5 ; 37,5]
    # [−5 ; 5] ∪ [22,5 ; 37,5] : 5 s avant, 5 + 15 = 20 s après.
    assert portions(j.entrees, F)[1] == {"vu_avant_s": 5.0, "vu_apres_s": 20.0}


@pytest.mark.parametrize("ancien", [False, True])
def test_changement_de_longueur_de_page(ancien):
    """Le changement de longueur garde le centre de la page, puis borne ; la longueur
    suit le lecteur d'un segment à l'autre. Mêmes pages, que le journal porte
    ``debut_ms`` (nouveau format) ou non (règles de navigation)."""
    j = J()
    if ancien:
        j("affichage", rang=1)
        j("navigation", rang=1, action="page_suivante", debut_ms=30000)  # [30 ; 40]
        j("longueur_page", rang=1, page_s=30)  # centre 35 → début 20, borné à 10
        j("validation", reponse={"rang": 1})
        j("affichage", rang=2)  # page de 30 s, centrée : [−15 ; 15]
        j("longueur_page", rang=2, page_s=10)  # centre 0 : [−5 ; 5]
    else:
        j("affichage", rang=1, debut_ms=-5000, page_s=10)
        j("navigation", rang=1, action="page_suivante", debut_ms=30000)
        j("longueur_page", rang=1, page_s=30, debut_ms=10000)
        j("validation", reponse={"rang": 1})
        j("affichage", rang=2, debut_ms=-15000, page_s=30)
        j("longueur_page", rang=2, page_s=10, debut_ms=-5000)
    pages = pages_affichees(j.entrees, F)
    assert pages[1] == [(-5, 5), (30, 40), (10, 40)]
    assert pages[2] == [(-15, 15), (-5, 5)]
    assert portions(j.entrees, F) == {
        1: {"vu_avant_s": 5.0, "vu_apres_s": 35.0},
        2: {"vu_avant_s": 15.0, "vu_apres_s": 15.0},
    }


def test_reprise_dans_une_autre_session():
    """Fermeture puis reprise de la même présentation : la nouvelle session repart de
    la page par défaut (ancien format) ; les pages des deux sessions s'additionnent."""
    j = J()("affichage", rang=1)
    j("longueur_page", rang=1, page_s=30)  # [−15 ; 15]
    j.nouvelle_session("b")
    j("affichage", rang=1)  # page par défaut, 10 s : [−5 ; 5]
    j("navigation", rang=1, action="frise", debut_ms=30000)  # [30 ; 40]
    j("validation", reponse={"rang": 1})
    assert pages_affichees(j.entrees, F)[1] == [(-5, 5), (-15, 15), (-5, 5), (30, 40)]
    assert portions(j.entrees, F)[1] == {"vu_avant_s": 15.0, "vu_apres_s": 25.0}


def test_verrouillage_garde_la_page():
    j = J()("affichage", rang=1, debut_ms=-5000, page_s=10)
    j("navigation", rang=1, action="page_suivante", debut_ms=5000)
    j("verrouillage", inactivite_min=15)("deverrouillage")
    j("longueur_page", rang=1, page_s=30)  # ancien format : centre 10 → [−5 ; 25]
    assert pages_affichees(j.entrees, F)[1][-1] == (-5, 25)


def test_reouverture_compte_les_deux_lectures():
    j = J()("affichage", rang=1, debut_ms=-5000, page_s=10)
    j("validation", reponse={"rang": 1})("reouverture", rang=1)
    j("affichage", rang=1, debut_ms=-5000, page_s=10)
    j("navigation", rang=1, action="page_suivante", debut_ms=5000)
    j("validation", reponse={"rang": 1})
    assert portions(j.entrees, F)[1] == {"vu_avant_s": 5.0, "vu_apres_s": 15.0}


def test_reponses_completees_ancien_format():
    """Un export d'avant la version 1.0.0-rc3 (sans ``debut_ms`` ni ``n_sessions``) se
    lit toujours : les réponses reçoivent la portion affichée, déduite des règles."""
    rep = {"rang": 1, "bloc": 1, "reponse": "non", "presentation_id": "p", "store_id": "s"}
    journal = [
        {"session": "a", "type": "ouverture", "details": {}},
        {"session": "a", "type": "affichage", "details": {"rang": 1, "bloc": 1}},
        {"session": "a", "type": "validation", "details": {"reponse": rep}},
    ]
    x = Lecture("L1", "p", 1, "0", [ExportLu(None, {"journal": journal}, [])])  # type: ignore[arg-type]
    (r,) = x.reponses
    assert r["vu_avant_s"] == 5.0 and r["vu_apres_s"] == 5.0
    assert "n_sessions" not in r


def test_ligne_de_commande(tmp_path, capsys):
    import json

    from suivi import portion

    j = J()("affichage", rang=1, debut_ms=-5000, page_s=10)
    j("longueur_page", rang=1, page_s=30, debut_ms=-15000)
    j("navigation", rang=1, action="page_suivante", debut_ms=10000)
    chemin = tmp_path / "export_x.json"
    chemin.write_text(json.dumps({"journal": j.entrees}), encoding="utf-8")
    assert portion.main([str(chemin)]) == 0
    nouveau = capsys.readouterr().out
    assert nouveau == "rang 1 : 15 s avant, 40 s après\n"
    assert portion.main([str(chemin), "--regles"]) == 0
    assert capsys.readouterr().out == nouveau
    assert all("debut_ms" not in e["details"] for e in portion.sans_debut_de_page(j.entrees)[:2])


def test_page_de_20_s(tmp_path, capsys):
    """Page de 20 s à l'ouverture (1.0.0-rc4) : mêmes portions par les champs du journal
    et par les règles, avec ``--page-defaut 20``."""
    import json

    from suivi import portion

    j = J()("affichage", rang=1, debut_ms=-10000, page_s=20)
    j("navigation", rang=1, action="page_suivante", debut_ms=10000)
    j("longueur_page", rang=1, page_s=30, debut_ms=5000)
    j("longueur_page", rang=1, page_s=10, debut_ms=15000)
    chemin = tmp_path / "export_x.json"
    chemin.write_text(json.dumps({"journal": j.entrees}), encoding="utf-8")
    assert portion.main([str(chemin)]) == 0
    nouveau = capsys.readouterr().out
    assert nouveau == "rang 1 : 10 s avant, 35 s après\n"
    assert portion.main([str(chemin), "--regles", "--page-defaut", "20"]) == 0
    assert capsys.readouterr().out == nouveau
