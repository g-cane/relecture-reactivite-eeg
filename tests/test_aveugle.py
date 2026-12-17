"""Aveugle (CAHIER_DES_CHARGES.md, § 1, § 4.5, § 5 et § 9), côté paquets.

Paquets construits par le vrai chemin de préparation (outils/generer_paquet_aveugle.py) :
vrais segments de plusieurs types, fantômes, doublons, ancres. On vérifie qu'on ne
peut pas les distinguer par la taille des blocs chiffrés, ni par les identifiants et
leur ordre, et qu'aucun champ de la clé n'apparaît dans un paquet, même déchiffré.
Le volet navigateur est dans web/tests/navigateur/aveugle.spec.ts.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from outils import generer_paquet_aveugle as gpa
from preparation import relec

MOTIF_ID = re.compile(f"[{relec.ALPHABET_ID}]{{{relec.LONGUEUR_ID}}}")
CLES_LIGNE_PLAN = {"rang", "bloc", "presentation_id", "store_id", "entrainement"}
CLES_META = {
    "store_id",
    "fs",
    "voies",
    "ecg_present",
    "echelles_uV",
    "i_t0",
    "n_utile",
    "n_total",
}


@pytest.fixture(scope="module")
def aveugle(tmp_path_factory) -> dict:
    return gpa.generer(tmp_path_factory.mktemp("aveugle"))


def _ouvrir(p: dict) -> relec.PaquetOuvert:
    return relec.ouvrir_paquet(Path(p["chemin"]), p["mot_de_passe"])


def _parcourir(obj: Any, chemin: str = "") -> Iterator[tuple[str, str | None, Any]]:
    """(chemin, clé, valeur) de chaque nœud d'un objet JSON."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield f"{chemin}.{k}", k, v
            yield from _parcourir(v, f"{chemin}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield f"{chemin}[{i}]", None, v
            yield from _parcourir(v, f"{chemin}[{i}]")


def trouver_interdits(obj: Any, interdits: dict) -> list[str]:
    """Clés de la clé secrète et valeurs secrètes (catégories, segment_id, EEG,
    patient) trouvées dans ``obj``, clés comprises."""
    cles = {c.lower() for c in interdits["cles"]}
    valeurs = list(interdits["valeurs"])
    mots = re.compile(r"\b(" + "|".join(map(re.escape, gpa.CATEGORIES_SECRETES)) + r")\b", re.I)
    trouves = []
    for chemin, cle, v in _parcourir(obj):
        textes = [cle] if cle is not None else []
        if isinstance(v, str):
            textes.append(v)
        if cle is not None and cle.lower() in cles:
            trouves.append(f"{chemin} : clé secrète")
        for t in textes:
            if mots.search(t) or any(x in t for x in valeurs if len(x) >= 4):
                trouves.append(f"{chemin} : valeur secrète")
    return trouves


def test_jeu_de_test_complet(aveugle):
    """Le jeu contient bien ce qu'il faut distinguer : sinon le test ne prouverait rien."""
    segs = aveugle["segments"].values()
    categories = {s["categorie"] for s in segs}
    assert {"appel", "clap", "pince", "fantome", "entrainement"} <= categories
    assert sum(s["doublon"] for s in segs) >= 4
    assert any(s["ancre"] for s in segs)
    assert {p["phase"] for p in aveugle["paquets"]} == {1, 2}


def test_detecteur_d_interdits(aveugle):
    """Le test échoue bien si un champ de catégorie ou de type apparaît."""
    interdits = aveugle["interdits"]
    assert trouver_interdits({"plan": [{"rang": 1, "categorie": "x"}]}, interdits)
    assert trouver_interdits({"note": "segment Fantome"}, interdits)
    assert trouver_interdits({"x": ["pince"]}, interdits)
    sid = next(iter(aveugle["segments"].values()))["segment_id"]
    assert trouver_interdits({"x": f"id={sid}"}, interdits)
    assert trouver_interdits({"type_stim": 1}, interdits) == []  # clé hors de la clé secrète
    assert trouver_interdits({"rang": 1, "store_id": "abcdefghij"}, interdits) == []


def test_blocs_chiffres_tous_de_meme_taille(aveugle):
    tailles = set()
    for p in aveugle["paquets"]:
        chemin = Path(p["chemin"])
        entete, prefixe = relec.lire_entete(chemin)
        assert sorted(entete) == sorted(relec.CLES_ENTETE)  # rien d'autre en clair
        t, n = entete["taille_bloc_chiffre"], entete["n_blocs_chiffres"]
        assert chemin.stat().st_size == len(prefixe) + n * t
        po = _ouvrir(p)
        assert {len(po.bloc_chiffre(k)) for k in range(n)} == {t}  # index compris
        tailles.add(t)
    # Même taille de bloc dans les quatre paquets, des deux phases.
    assert len(tailles) == 1


def test_identifiants_et_ordre(aveugle):
    segs = aveugle["segments"]
    ids_presentation = [s["presentation_id"] for s in segs.values()]
    tous = [*segs, *ids_presentation, *(p["id_paquet"] for p in aveugle["paquets"])]
    assert all(MOTIF_ID.fullmatch(i) for i in tous)
    assert len(set(tous)) == len(tous)
    for p in aveugle["paquets"]:
        idx = _ouvrir(p).index
        # Index : identifiants triés (donc sans ordre par catégorie), plan dans l'ordre de lecture.
        assert list(idx["blocs"]) == sorted(idx["blocs"])
        assert [x["rang"] for x in idx["plan"]] == list(range(1, len(idx["plan"]) + 1))
        assert all(set(x) == CLES_LIGNE_PLAN for x in idx["plan"])
        # Ni la place des blocs dans le fichier, ni le rang alphabétique des identifiants
        # ne séparent fantômes et vrais segments, ni doublons et segments uniques.
        numero = idx["blocs"]
        rang_alpha = {sid: k for k, sid in enumerate(sorted(numero))}
        for cle in ("fantome", "doublon"):
            if cle == "fantome":
                a = [s for s in numero if segs[s]["categorie"] == "fantome"]
            else:
                a = [s for s in numero if segs[s]["doublon"]]
            b = [s for s in numero if s not in set(a)]
            assert len(a) >= 2 and len(b) >= 2
            for position in (numero, rang_alpha):
                pa, pb = [position[s] for s in a], [position[s] for s in b]
                assert min(pa) < max(pb) and min(pb) < max(pa), (p["nom"], cle)
    # Les deux présentations d'un doublon n'ont rien en commun dans leurs identifiants.
    par_segment: dict[str, list[str]] = {}
    for sid, s in segs.items():
        par_segment.setdefault(s["segment_id"], []).append(sid)
    paires = [v for v in par_segment.values() if len(v) > 1]
    assert paires
    for paire in paires:
        for x in paire:
            for y in paire:
                if x != y:
                    assert x[:4] != y[:4]
                    assert segs[x]["presentation_id"][:4] != segs[y]["presentation_id"][:4]


def test_rien_de_la_cle_dans_les_paquets(aveugle):
    interdits = aveugle["interdits"]
    for p in aveugle["paquets"]:
        entete, _ = relec.lire_entete(Path(p["chemin"]))
        assert trouver_interdits(entete, interdits) == []
        po = _ouvrir(p)
        assert trouver_interdits(po.index, interdits) == [], p["nom"]
        for sid, meta, _ in po.segments():
            assert set(meta) == CLES_META
            assert meta["store_id"] == sid
            assert trouver_interdits(meta, interdits) == [], sid


def test_geometrie_independante_de_la_duree(aveugle):
    """Mêmes fs, i_t0, n_utile et n_total pour tous les segments, que la durée de
    stimulation de la clé soit nulle ou positive."""
    durees = {s["duree_stim_s"] for s in aveugle["segments"].values()}
    assert 0.0 in durees and any(d > 0 for d in durees)
    geometries = set()
    for p in aveugle["paquets"]:
        for _, meta, _ in _ouvrir(p).segments():
            geometries.add((meta["fs"], meta["i_t0"], meta["n_utile"], meta["n_total"]))
    assert len(geometries) == 1
    fs, i_t0, n_utile, n_total = geometries.pop()
    assert n_utile == n_total and 0 < i_t0 < n_total


def test_generateur_hors_depot():
    from preparation.config import RACINE_DEPOT

    with pytest.raises(SystemExit):
        gpa.generer(RACINE_DEPOT / "tmp_aveugle")
