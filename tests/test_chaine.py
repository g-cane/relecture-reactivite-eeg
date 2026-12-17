"""Chaîne d'empreintes et vérification des exports (suivi/chaine.py, § 6.7 et § 7)."""

from __future__ import annotations

import copy
import hashlib
import json

import pytest

from outils import generer_chaine_test
from suivi import chaine


def _journal() -> list[dict]:
    return generer_chaine_test.journal()


def _export(journal: list[dict]) -> dict:
    return {
        "format": chaine.FORMAT_EXPORT,
        "version_app": "0.1.0",
        "commit_app": "inconnu",
        "exporte_le": "2026-12-16T10:00:00.000Z",
        "id_paquet": "ab12",
        "lecteur": "L1",
        "phase": 1,
        "sha256_paquet": "f" * 64,
        "profil": None,
        "calibration": None,
        "reponses": list(chaine.rejouer(journal).values()),
        "n_entrees": len(journal),
        "empreinte_tete": chaine.tete(journal),
        "journal": journal,
    }


def _resceller(journal: list[dict]) -> list[dict]:
    precedente = chaine.EMPREINTE_ORIGINE
    sortie = []
    for e in journal:
        e = chaine.sceller(
            {**{k: v for k, v in e.items() if k != "empreinte"}, "empreinte_precedente": precedente}
        )
        precedente = e["empreinte"]
        sortie.append(e)
    return sortie


def test_canonique_forme():
    attendu = '{"a":{"c":"é","d":[1,2]},"b":1}'.encode()
    assert chaine.canonique({"b": 1, "a": {"d": [1, 2], "c": "é"}}) == attendu
    assert chaine.canonique(" \x00\x7f") == b'"\xe2\x80\xa8\\u0000\x7f"'


@pytest.mark.parametrize(
    "valeur",
    [1.5, float("nan"), 2**60, {"clé": 1}, {"a-b": 1}, {1: 2}, "\ud800", {1, 2}, b"x"],
)
def test_canonique_refuse(valeur):
    with pytest.raises(chaine.ErreurCanonique):
        chaine.canonique(valeur)


def test_chaine_intacte_et_rejeu():
    j = _journal()
    assert chaine.verifier_chaine(j) == []
    assert j[0]["empreinte_precedente"] == chaine.EMPREINTE_ORIGINE
    r = chaine.rejouer(j)
    assert list(r) == [1, 2]
    assert r[1]["artefact"] is False  # la recotation après réouverture l'emporte


def test_chaine_detecte_les_alterations():
    j = _journal()
    modifie = copy.deepcopy(j)
    modifie[3]["details"]["reponse"]["artefact"] = False
    assert "entrée 3 : empreinte incorrecte" in chaine.verifier_chaine(modifie)
    assert chaine.verifier_chaine(j[:2] + j[3:])
    assert chaine.verifier_chaine([j[0], j[2], j[1], *j[3:]])
    sans_champ = copy.deepcopy(j)
    del sans_champ[1]["session"]
    assert "entrée 1 : champs inattendus" in chaine.verifier_chaine(sans_champ)
    flottant = copy.deepcopy(j)
    flottant[2]["t_mono_ms"] = 1.5
    assert "entrée 2 : contenu non canonique" in chaine.verifier_chaine(flottant)
    # Tout resceller depuis une entrée modifiée garde une chaîne valide, mais change la tête.
    reecrite = copy.deepcopy(j)
    reecrite[2]["details"]["debut_ms"] = 0
    reecrite = _resceller(reecrite)
    assert chaine.verifier_chaine(reecrite) == []
    assert chaine.tete(reecrite) != chaine.tete(j)


def test_verifier_export():
    j = _journal()
    x = _export(j)
    assert chaine.verifier_export(x) == []
    cas = {
        "n_entrees": lambda e: e.update(n_entrees=e["n_entrees"] + 1),
        "tête": lambda e: e.update(empreinte_tete="0" * 64),
        "réponse": lambda e: e["reponses"][0].update(artefact=True),
        "réponse retirée": lambda e: e["reponses"].pop(),
        "sha256": lambda e: e.update(sha256_paquet="a" * 64),
        "lecteur": lambda e: e.update(lecteur="L2"),
        "format": lambda e: e.update(format="autre"),
        "journal tronqué": lambda e: e["journal"].pop(),
    }
    for nom, alterer in cas.items():
        y = copy.deepcopy(x)
        alterer(y)
        assert chaine.verifier_export(y), nom


def test_ligne_de_commande(tmp_path, capsys):
    j = _journal()
    bon = tmp_path / "bon.json"
    bon.write_text(json.dumps(_export(j), ensure_ascii=False), encoding="utf-8")
    liste = tmp_path / "liste.json"
    liste.write_text(json.dumps(j), encoding="utf-8")
    assert chaine.main([str(bon), str(liste)]) == 0
    assert capsys.readouterr().out.count("intègre") == 2
    mauvais = tmp_path / "mauvais.json"
    x = _export(j)
    x["journal"][1]["details"]["sha256_paquet"] = "e" * 64
    mauvais.write_text(json.dumps(x), encoding="utf-8")
    assert chaine.main([str(mauvais)]) == 1
    assert "empreinte incorrecte" in capsys.readouterr().out
    assert chaine.main([]) == 2


def test_suite_d_exports(tmp_path, capsys):
    j = _journal()
    exports = [(f"e{k}.json", _export(j[:k])) for k in (len(j) - 4, len(j) - 2, len(j))]
    assert chaine.verifier_suite(exports) == {("L1", "ab12"): []}
    # L'ordre des fichiers n'importe pas ; un export retéléchargé (identique) passe.
    assert chaine.verifier_suite([exports[2], exports[0], exports[1], exports[1]]) == {
        ("L1", "ab12"): []
    }
    # Un export isolé, ou d'un autre paquet, ne forme pas de suite.
    autre = {**_export(j), "id_paquet": "cd34"}
    assert chaine.verifier_suite([exports[0], ("x.json", autre)]) == {}

    # Une branche divergente : chaîne intègre, mais elle ne prolonge pas la plus courte.
    divergent = copy.deepcopy(j[: len(j) - 2])
    divergent[-1]["details"] = {**divergent[-1]["details"], "marque": 1}
    divergent = _resceller(divergent)
    x = _export(divergent)
    assert chaine.verifier_export(x) == []
    erreurs = chaine.verifier_suite([exports[0], ("div.json", x), exports[2]])[("L1", "ab12")]
    assert any("ne prolonge pas" in e for e in erreurs)

    chemins = []
    for nom, e in [*exports, ("div.json", x)]:
        (tmp_path / nom).write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")
        chemins.append(str(tmp_path / nom))
    assert chaine.main(chemins[:3]) == 0
    assert "3 exports, chacun prolonge le précédent" in capsys.readouterr().out
    assert chaine.main(chemins) == 1
    assert "ne prolonge pas" in capsys.readouterr().out


def test_generateur_hors_depot(tmp_path):
    from preparation.config import RACINE_DEPOT

    with pytest.raises(SystemExit):
        generer_chaine_test.generer(RACINE_DEPOT / "tmp_chaine")
    contenu = generer_chaine_test.generer(tmp_path)
    assert (tmp_path / "chaine_python.json").exists()
    for o in contenu["objets"]:
        assert hashlib.sha256(o["canonique"].encode("utf-8")).hexdigest() == o["sha256"]
