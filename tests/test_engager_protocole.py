"""Tests de preparation/engager_protocole.py (engagement du protocole, ajout seul)."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from outils import verifier_absence_donnees as vad
from preparation import engager_protocole as ep
from preparation.config import RACINE_DEPOT

SCRIPT = RACINE_DEPOT / "preparation" / "engager_protocole.py"


def _pdf(dossier: Path, nom: str = "protocole_v1.0.pdf", contenu: bytes | None = None) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / nom
    chemin.write_bytes(contenu if contenu is not None else b"%PDF-1.7\n" + os.urandom(4096))
    return chemin


def _lire(eng: Path) -> list[dict]:
    return json.loads((eng / "protocole.json").read_text(encoding="utf-8"))


def _git(depot: Path, *args: str) -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
    }
    subprocess.run(
        ["git", "-c", "commit.gpgsign=false", *args],
        cwd=depot,
        env=env,
        check=True,
        capture_output=True,
    )


def test_premier_engagement(tmp_path):
    pdf = _pdf(tmp_path / "hors_depot")
    eng = tmp_path / "engagements"
    e = ep.engager(pdf, "1.0", eng)
    assert set(e) == {"version", "date", "nom_fichier", "sha256"}
    assert e["version"] == "1.0"
    assert e["nom_fichier"] == "protocole_v1.0.pdf"
    assert e["sha256"] == hashlib.sha256(pdf.read_bytes()).hexdigest()
    assert _lire(eng) == [e]
    # Le PDF n'est pas copié : protocole.json est le seul fichier produit.
    assert sorted(p.name for p in eng.iterdir()) == ["protocole.json"]
    # Le garde-fou accepte le fichier produit.
    contenu = (eng / "protocole.json").read_bytes()
    assert vad.verifier_contenu("engagements/protocole.json", contenu) == []


def test_amendements_a_la_suite(tmp_path):
    eng = tmp_path / "engagements"
    e10 = ep.engager(_pdf(tmp_path / "p", "protocole_v1.0.pdf"), "1.0", eng)
    avant = (eng / "protocole.json").read_text(encoding="utf-8")
    e11 = ep.engager(_pdf(tmp_path / "p", "protocole_v1.1.pdf"), "1.1", eng)
    e12 = ep.engager(_pdf(tmp_path / "p", "protocole_v1.2.pdf"), "1.2", eng)
    assert _lire(eng) == [e10, e11, e12]
    # L'entrée existante est restée identique, octet pour octet.
    apres = json.dumps(_lire(eng)[:1], indent=2, ensure_ascii=False)
    assert json.loads(apres) == json.loads(avant)
    assert vad.prolonge(avant.encode(), (eng / "protocole.json").read_bytes())


def test_version_deja_presente_refusee(tmp_path):
    eng = tmp_path / "engagements"
    ep.engager(_pdf(tmp_path / "p", "a.pdf"), "1.0", eng)
    avant = (eng / "protocole.json").read_bytes()
    with pytest.raises(ep.Refus, match="déjà engagée"):
        ep.engager(_pdf(tmp_path / "p", "b.pdf"), "1.0", eng)
    with pytest.raises(ep.Refus, match="suivre"):
        ep.engager(_pdf(tmp_path / "p", "c.pdf"), "0.9", eng)
    assert (eng / "protocole.json").read_bytes() == avant


def test_meme_fichier_refuse_sous_une_autre_version(tmp_path):
    eng = tmp_path / "engagements"
    pdf = _pdf(tmp_path / "p")
    ep.engager(pdf, "1.0", eng)
    with pytest.raises(ep.Refus, match="déjà engagé"):
        ep.engager(pdf, "1.1", eng)


@pytest.mark.parametrize("version", ["1", "v1.0", "1.0.0", "1.a", "", "1.0 "])
def test_version_mal_formee(tmp_path, version):
    with pytest.raises(ep.Refus, match="X.Y"):
        ep.engager(_pdf(tmp_path / "p"), version, tmp_path / "engagements")
    assert not (tmp_path / "engagements" / "protocole.json").exists()


@pytest.mark.parametrize(
    "nom", ["protocole v1.pdf", "protocole_é.pdf", "protocole.docx", ".cache.pdf"]
)
def test_nom_de_fichier_refuse(tmp_path, nom):
    with pytest.raises(ep.Refus, match="nom de fichier"):
        ep.engager(_pdf(tmp_path / "p", nom), "1.0", tmp_path / "engagements")


def test_nom_ressemblant_a_un_code_patient(tmp_path):
    nom = "R" + "C" + "042_protocole.pdf"  # assemblé à l'exécution
    with pytest.raises(ep.Refus, match="code patient"):
        ep.engager(_pdf(tmp_path / "p", nom), "1.0", tmp_path / "engagements")


def test_chemin_dans_le_depot_refuse(tmp_path):
    with pytest.raises(ep.Refus, match="hors du dépôt"):
        ep.engager(RACINE_DEPOT / "README.md", "1.0", tmp_path / "engagements")
    # Un lien hors du dépôt qui pointe dedans est aussi refusé.
    lien = tmp_path / "protocole.pdf"
    lien.symlink_to(RACINE_DEPOT / "README.md")
    with pytest.raises(ep.Refus, match="hors du dépôt"):
        ep.engager(lien, "1.0", tmp_path / "engagements")
    assert not (tmp_path / "engagements").exists()


def test_fichier_introuvable(tmp_path):
    with pytest.raises(ep.Refus, match="introuvable"):
        ep.engager(tmp_path / "absent.pdf", "1.0", tmp_path / "engagements")


@pytest.mark.parametrize(
    "contenu",
    [
        b"{pas du json",
        b'{"version": "1.0"}',
        json.dumps([{"version": "1.0", "date": "2027-01-01", "sha256": "a" * 64}]).encode(),
    ],
)
def test_fichier_existant_altere_refuse(tmp_path, contenu):
    eng = tmp_path / "engagements"
    eng.mkdir()
    (eng / "protocole.json").write_bytes(contenu)
    with pytest.raises(ep.Refus, match="corrigez-le"):
        ep.engager(_pdf(tmp_path / "p"), "1.1", eng)
    assert (eng / "protocole.json").read_bytes() == contenu


def test_entree_committee_modifiee_ou_supprimee_refusee(tmp_path):
    depot = tmp_path / "depot"
    eng = depot / "engagements"
    depot.mkdir()
    _git(depot, "init", "-q", "-b", "main")
    ep.engager(_pdf(tmp_path / "p", "a.pdf"), "1.0", eng)
    _git(depot, "add", ".")
    _git(depot, "commit", "-q", "-m", "engagement 1.0")
    committe = (eng / "protocole.json").read_bytes()

    # Une entrée committée modifiée à la main : refus, rien n'est écrit.
    entrees = json.loads(committe)
    entrees[0]["sha256"] = "b" * 64
    altere = (json.dumps(entrees, indent=2) + "\n").encode()
    (eng / "protocole.json").write_bytes(altere)
    with pytest.raises(ep.Refus, match="ajout seul"):
        ep.engager(_pdf(tmp_path / "p", "b.pdf"), "1.1", eng)
    assert (eng / "protocole.json").read_bytes() == altere

    # Une entrée committée supprimée : refus aussi.
    (eng / "protocole.json").write_text("[]\n", encoding="utf-8")
    with pytest.raises(ep.Refus, match="ajout seul"):
        ep.engager(_pdf(tmp_path / "p", "b.pdf"), "1.1", eng)

    # Restaurée, l'ajout passe et prolonge la version committée.
    (eng / "protocole.json").write_bytes(committe)
    ep.engager(_pdf(tmp_path / "p", "b.pdf"), "1.1", eng)
    assert vad.prolonge(committe, (eng / "protocole.json").read_bytes())


def test_ligne_de_commande_n_affiche_que_version_et_empreinte(tmp_path):
    pdf = _pdf(tmp_path / "secret_dossier", "protocole_v1.0.pdf")
    eng = tmp_path / "engagements"
    commande = [sys.executable, str(SCRIPT), str(pdf), "--version", "1.0"]
    commande += ["--dossier-engagements", str(eng)]

    def lancer() -> subprocess.CompletedProcess:
        return subprocess.run(commande, capture_output=True, text=True, cwd=tmp_path)

    r = lancer()
    assert r.returncode == 0, r.stderr
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    assert r.stdout.splitlines() == ["version : 1.0", f"sha256  : {sha}"]
    assert r.stderr == ""
    # En cas de refus, le message ne recopie pas le chemin.
    r = lancer()
    assert r.returncode == 1
    assert r.stdout == ""
    assert "secret_dossier" not in r.stderr and "REFUSÉ" in r.stderr
