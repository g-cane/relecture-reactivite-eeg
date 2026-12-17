"""Construction du site Pages : tags, versions, contrôle du build, page d'accueil."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from outils import construire_site as cs


@pytest.mark.parametrize(
    ("tag", "version"),
    [
        ("v1.0", "1.0.0"),
        ("v1.0-rc1", "1.0.0-rc1"),
        ("v1.0.2", "1.0.2"),
        ("v2.1-rc12", "2.1.0-rc12"),
    ],
)
def test_version_attendue(tag: str, version: str):
    assert cs.version_attendue(tag) == version


@pytest.mark.parametrize("tag", ["v1", "1.0", "v1.0-beta", "v1.0/../x", "v1.0-rc", "v1.0 "])
def test_tag_refuse(tag: str):
    with pytest.raises(cs.ErreurSite):
        cs.version_attendue(tag)


def test_ordre_des_versions():
    tags = ["v1.0", "v1.1-rc1", "v1.0-rc2", "v1.0-rc1", "v1.0.1", "v1.10"]
    assert sorted(tags, key=cs.cle_tri) == [
        "v1.0-rc1",
        "v1.0-rc2",
        "v1.0",
        "v1.0.1",
        "v1.1-rc1",
        "v1.10",
    ]


def _build(d: Path, *fichiers: str) -> Path:
    for f in ("index.html", cs.NOM_GUIDE_PDF, *fichiers):
        p = d / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
    return d


def test_controle_build_conforme(tmp_path: Path):
    d = _build(tmp_path, "assets/index-abc.js", "assets/index-abc.css", "paquet_demo.relec")
    assert cs.controler_version(d, "v1.0") == []


@pytest.mark.parametrize(
    "intrus",
    ["export_L1_phase1_bloc01.json", "assets/paquet_demo.relec", "autre.relec", "a.csv", "b.h5"],
)
def test_controle_build_refuse_un_fichier_non_admis(tmp_path: Path, intrus: str):
    d = _build(tmp_path, intrus)
    ecarts = cs.controler_version(d, "v1.0")
    assert len(ecarts) == 1 and "non admis" in ecarts[0]


def test_controle_build_exige_index_et_guide(tmp_path: Path):
    ecarts = cs.controler_version(tmp_path, "v1.0")
    assert any("index.html" in e for e in ecarts)
    assert any(cs.NOM_GUIDE_PDF in e for e in ecarts)


def test_page_accueil():
    page = cs.page_accueil(["v1.0-rc1", "v1.0"])
    assert "default-src 'none'" in page
    assert "<script" not in page
    liens = re.findall(r'href="([^"]+)"', page)
    assert liens == [
        "data:,",
        "./v1.0/",
        f"./v1.0/{cs.NOM_GUIDE_PDF}",
        "./v1.0-rc1/",
        f"./v1.0-rc1/{cs.NOM_GUIDE_PDF}",
    ]


def test_sortie_non_vide_refusee(tmp_path: Path):
    (tmp_path / "reste.txt").write_text("x")
    with pytest.raises(cs.ErreurSite, match="pas vide"):
        cs.construire(tmp_path, ["v1.0"])


def test_tag_mal_forme_refuse_avant_construction(tmp_path: Path):
    with pytest.raises(cs.ErreurSite, match="non reconnu"):
        cs.construire(tmp_path / "site", ["v1.0", "essai"])
    assert not (tmp_path / "site").exists()
