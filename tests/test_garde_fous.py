"""Tests du garde-fou anti-données (outils/verifier_absence_donnees.py).

Les codes patients de test sont construits à l'exécution, jamais écrits en
littéral : le dépôt lui-même doit passer le garde-fou (accord de Grégoire, Q1).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from outils import verifier_absence_donnees as vad

RACINE = Path(__file__).resolve().parents[1]
SCRIPT = RACINE / "outils" / "verifier_absence_donnees.py"

# Codes synthétiques, assemblés à l'exécution.
CODE_RC = "R" + "C" + "042"
CODE_PT = "P" + "T" + "7"
CODE_NEU = "N" + "EU" + "13"
HEX64 = "a" * 64


# --------------------------------------------------------------------------
# Règles unitaires


@pytest.mark.parametrize(
    "chemin",
    [
        "a.edf", "b/A.EDF", "x.bdf", "x.fif", "x.h5", "x.hdf5", "x.npz", "x.npy",
        "x.mat", "x.csv", "x.CSV", "x.xlsx", "x.xls", "paquet.relec", "x.db",
        "x.sqlite", "export_L1_phase1_bloc01_20270101-1200.json",
        "config_local.yaml", "relecture_secret/notes.md", "graine.txt",
        "sous/graine_phase1.txt", "mots_de_passe.txt", "TABLE_CORRESPONDANCE_2026.txt",
        "cle_segments.md", "cache_signaux_phase1.bin", ".env",
    ],
)  # fmt: skip
def test_noms_interdits(chemin):
    assert vad.verifier_nom(chemin), chemin


@pytest.mark.parametrize(
    "chemin",
    [
        "web/montages.json", "web/filtres_sos.json", "web/package.json",
        "preparation/preparer_segments.py", "README.md", "config_lecture.yaml",
        "config_local.exemple.yaml", "tests/test_graine_determinisme.py",
        "engagements/phase1.json",
    ],
)  # fmt: skip
def test_noms_permis(chemin):
    assert vad.verifier_nom(chemin) == [], chemin


def test_code_dans_le_chemin():
    assert vad.verifier_nom(f"notes/{CODE_RC}_resume.md")


@pytest.mark.parametrize("code", [CODE_RC, CODE_PT, CODE_NEU])
@pytest.mark.parametrize("gabarit", ["{c}", "x_{c}_y", "eeg {c}.", "({c})", "-{c}\n"])
def test_codes_patients_detectes(code, gabarit):
    contenu = ("ligne 1\n" + gabarit.format(c=code)).encode()
    violations = vad.verifier_contenu("notes.txt", contenu)
    assert violations and violations[0].ligne == 2


@pytest.mark.parametrize(
    "texte",
    ["SCRIPT2", "CONCEPT3", "ARC123", "rc123", "pt5", "NEUTRE", "RC12", "neu4", "Fp1 T7 T8"],
)
def test_faux_positifs_evites(texte):
    assert vad.verifier_contenu("notes.txt", texte.encode()) == []


def test_taille_maximale():
    assert vad.verifier_contenu("gros.txt", b"a" * 1_000_000) == []
    assert vad.verifier_contenu("gros.txt", b"a" * 1_000_001)


def test_package_lock_ignore_seulement_integrity_et_resolved():
    propre = {
        "packages": {
            "node_modules/x": {
                "version": "1.0.0",
                "resolved": f"https://registry.npmjs.org/x/-/x-1.0.0{CODE_PT}.tgz",
                "integrity": f"sha512-ab+{CODE_RC}/cd==",
            }
        }
    }
    contenu = json.dumps(propre, indent=2).encode()
    assert vad.verifier_contenu("web/package-lock.json", contenu) == []
    # Ailleurs dans le fichier, le motif reste interdit.
    propre["packages"]["node_modules/x"]["description"] = CODE_NEU
    contenu = json.dumps(propre, indent=2).encode()
    assert vad.verifier_contenu("web/package-lock.json", contenu)
    # Et l'exception ne vaut que pour package-lock.json.
    assert vad.verifier_contenu("web/autre.json", f'"integrity": "{CODE_RC}"'.encode())


# --------------------------------------------------------------------------
# Engagements


def _engagement(d: dict) -> list:
    return vad.verifier_contenu("engagements/phase1.json", json.dumps(d).encode())


def test_engagement_valide():
    ok = {
        "phase": 1,
        "algorithme": "sha256",
        "date": "2027-01-15T10:30:00+01:00",
        "version_code": "v1.0",
        "commit": "b" * 40,
        "sha256": {"cle_segments": HEX64, "graine_salee": HEX64, "paquets": [HEX64, HEX64]},
    }
    assert _engagement(ok) == []


@pytest.mark.parametrize(
    "fautif",
    [
        {"graine": "123456"},
        {"sha256": {"cle": "A" * 64}},  # majuscules refusées
        {"sha256": {"cle": "a" * 63}},
        {"n_appels": 120},
        {"ratio_fantomes": 0.25},
        {"note": "texte libre"},
        {"date": "15/01/2027"},
        {"phase": 3},
        {"ok": True},
        {"Cle": HEX64},
        {"version_code": "secret"},
    ],
)
def test_engagement_refuse(fautif):
    assert _engagement(fautif)


def test_engagement_illisible_ou_mal_place():
    assert vad.verifier_contenu("engagements/phase1.json", b"{pas du json")
    assert vad.verifier_contenu("engagements/phase1.json", b"[]")
    assert vad.verifier_contenu("engagements/notes.txt", b"rien")
    assert vad.verifier_contenu("engagements/sous/phase1.json", b"{}")
    assert vad.verifier_contenu("engagements/README.md", b"# Engagements") == []


def _protocole(entrees: object) -> list:
    return vad.verifier_contenu("engagements/protocole.json", json.dumps(entrees).encode())


ENTREE_PROTOCOLE = {
    "version": "1.0",
    "date": "2027-01-10T09:00:00Z",
    "nom_fichier": "protocole_PRONOSTICLINIC_v1.0.pdf",
    "sha256": HEX64,
}


def test_protocole_valide():
    assert _protocole([]) == []
    assert _protocole([ENTREE_PROTOCOLE]) == []
    assert _protocole([ENTREE_PROTOCOLE, {**ENTREE_PROTOCOLE, "version": "1.1"}]) == []


@pytest.mark.parametrize(
    "fautif",
    [
        {"protocole": [ENTREE_PROTOCOLE]},  # un objet au lieu d'une liste
        [ENTREE_PROTOCOLE, ENTREE_PROTOCOLE],  # version en double
        [{**ENTREE_PROTOCOLE, "note": "x"}],  # champ en trop
        [{k: v for k, v in ENTREE_PROTOCOLE.items() if k != "date"}],
        [{**ENTREE_PROTOCOLE, "version": "1"}],
        [{**ENTREE_PROTOCOLE, "version": 1.0}],
        [{**ENTREE_PROTOCOLE, "date": "10/01/2027"}],
        [{**ENTREE_PROTOCOLE, "sha256": "A" * 64}],
        [{**ENTREE_PROTOCOLE, "nom_fichier": "texte libre avec des espaces.pdf"}],
        [{**ENTREE_PROTOCOLE, "nom_fichier": "protocole.docx"}],
        [{**ENTREE_PROTOCOLE, "nom_fichier": f"{CODE_RC}.pdf"}],
        [{**ENTREE_PROTOCOLE, "nom_fichier": "x" * 120 + ".pdf"}],
    ],
)
def test_protocole_refuse(fautif):
    assert _protocole(fautif)


def test_prolonge():
    a = json.dumps([ENTREE_PROTOCOLE]).encode()
    b = json.dumps([ENTREE_PROTOCOLE, {**ENTREE_PROTOCOLE, "version": "1.1"}]).encode()
    assert vad.prolonge(None, a) and vad.prolonge(a, a) and vad.prolonge(a, b)
    assert not vad.prolonge(b, a)  # suppression
    assert not vad.prolonge(a, None)  # fichier supprimé
    modifie = json.dumps([{**ENTREE_PROTOCOLE, "sha256": "b" * 64}]).encode()
    assert not vad.prolonge(a, modifie)


# --------------------------------------------------------------------------
# Ligne de commande et dépôts git temporaires


def _git(depot: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
    }
    return subprocess.run(
        ["git", "-c", "commit.gpgsign=false", *args],
        cwd=depot,
        env=env,
        check=check,
        capture_output=True,
        text=True,
    )


def _script(depot: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], cwd=depot, capture_output=True, text=True
    )


@pytest.fixture
def depot(tmp_path: Path) -> Path:
    d = tmp_path / "depot"
    d.mkdir()
    _git(d, "init", "-q", "-b", "main")
    (d / "README.md").write_text("# Dépôt de test\n")
    _git(d, "add", ".")
    _git(d, "commit", "-q", "-m", "initial")
    return d


def test_cli_masque_les_codes_dans_les_messages(depot: Path):
    (depot / "notes.txt").write_text(f"patient {CODE_RC}\n")
    (depot / f"{CODE_NEU}.md").write_text("x\n")
    r = _script(depot, "notes.txt", f"{CODE_NEU}.md")
    assert r.returncode == 1
    sortie = r.stdout + r.stderr
    assert "REFUSÉ" in sortie
    for code in (CODE_RC, CODE_NEU):
        assert code not in sortie


def test_cli_arbre_et_historique(depot: Path):
    assert _script(depot, "--arbre", "--historique").returncode == 0
    # Un fichier interdit committé (en forçant), puis supprimé :
    (depot / "fuite.csv").write_text("a,b\n")
    _git(depot, "add", "-f", "fuite.csv")
    _git(depot, "commit", "-q", "-m", "fuite")
    _git(depot, "rm", "-q", "fuite.csv")
    _git(depot, "commit", "-q", "-m", "retrait")
    assert _script(depot, "--arbre").returncode == 0  # l'arbre actuel est propre...
    r = _script(depot, "--historique")  # ...mais l'historique ne l'est pas.
    assert r.returncode == 1 and "fuite.csv" in r.stderr


def test_cli_historique_detecte_un_contenu_dans_une_autre_branche(depot: Path):
    _git(depot, "checkout", "-q", "-b", "autre")
    (depot / "notes.md").write_text(f"{CODE_PT}\n")
    _git(depot, "add", "notes.md")
    _git(depot, "commit", "-q", "-m", "notes")
    _git(depot, "checkout", "-q", "main")
    assert _script(depot, "--arbre").returncode == 0
    assert _script(depot, "--historique").returncode == 1


def _config_hooks_locaux() -> dict:
    """Seulement les hooks locaux de la vraie configuration (aucun réseau)."""
    config = yaml.safe_load((RACINE / ".pre-commit-config.yaml").read_text())
    config["repos"] = [r for r in config["repos"] if r["repo"] == "local"]
    return config


def _executable_pre_commit() -> str:
    voisin = Path(sys.executable).parent / "pre-commit"
    trouve = shutil.which("pre-commit") or (str(voisin) if voisin.exists() else None)
    assert trouve, "pre-commit est requis (requirements-dev.txt)"
    return trouve


@pytest.fixture
def depot_avec_hooks(depot: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    pc = _executable_pre_commit()
    monkeypatch.setenv("PRE_COMMIT_HOME", str(tmp_path / "cache_pre_commit"))
    (depot / "outils").mkdir()
    shutil.copy(SCRIPT, depot / "outils" / SCRIPT.name)
    (depot / ".pre-commit-config.yaml").write_text(yaml.safe_dump(_config_hooks_locaux()))
    r = subprocess.run([pc, "install"], cwd=depot, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (depot / ".git" / "hooks" / "pre-commit").exists()
    assert (depot / ".git" / "hooks" / "pre-push").exists()
    _git(depot, "add", ".")
    r = _git(depot, "commit", "-q", "-m", "hooks", check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    return depot


CAS_REFUSES = [
    ("signal.edf", b"0 " * 10),
    ("table.csv", b"eeg,onset_s\n"),
    ("export_L1_phase1_bloc01_20270101-1200.json", b"{}"),
    ("config_local.yaml", b"dossier_edf: x\n"),
    ("gros.txt", b"a" * 1_100_000),
    ("notes.md", None),  # contenu avec code patient, construit plus bas
    ("engagements/phase1.json", b'{"n_appels": 100}'),
]


@pytest.mark.parametrize(("nom", "contenu"), CAS_REFUSES)
def test_hook_refuse_le_commit(depot_avec_hooks: Path, nom: str, contenu: bytes | None):
    d = depot_avec_hooks
    if contenu is None:
        contenu = f"segment {CODE_RC}\n".encode()
    (d / nom).parent.mkdir(parents=True, exist_ok=True)
    (d / nom).write_bytes(contenu)
    _git(d, "add", "-f", nom)  # même en forçant l'ajout malgré le .gitignore
    r = _git(d, "commit", "-q", "-m", "essai", check=False)
    assert r.returncode != 0
    assert _git(d, "log", "--oneline").stdout.count("\n") == 2  # aucun nouveau commit


def test_hook_accepte_un_commit_legitime(depot_avec_hooks: Path):
    d = depot_avec_hooks
    (d / "engagements").mkdir()
    (d / "engagements" / "phase1.json").write_text(json.dumps({"sha256": {"cle": HEX64}}))
    (d / "script.py").write_text("print('SCRIPT2 ok')\n")
    _git(d, "add", ".")
    r = _git(d, "commit", "-q", "-m", "légitime", check=False)
    assert r.returncode == 0, r.stdout + r.stderr


def _ecrire_protocole(d: Path, entrees: list) -> None:
    (d / "engagements").mkdir(exist_ok=True)
    (d / "engagements" / "protocole.json").write_text(json.dumps(entrees, indent=2) + "\n")


def test_hook_protocole_en_ajout_seul(depot_avec_hooks: Path):
    d = depot_avec_hooks
    v10 = dict(ENTREE_PROTOCOLE)
    v11 = {**ENTREE_PROTOCOLE, "version": "1.1", "sha256": "c" * 64}
    _ecrire_protocole(d, [v10])
    _git(d, "add", ".")
    assert _git(d, "commit", "-q", "-m", "protocole 1.0", check=False).returncode == 0
    n = _git(d, "log", "--oneline").stdout.count("\n")

    for fautif in ([{**v10, "sha256": "b" * 64}], [], [v11]):  # modifiée, vidée, remplacée
        _ecrire_protocole(d, fautif)
        _git(d, "add", ".")
        r = _git(d, "commit", "-q", "-m", "essai", check=False)
        assert r.returncode != 0, fautif
        assert "ajout seul" in r.stdout + r.stderr
    _git(d, "rm", "-q", "-f", "engagements/protocole.json")
    (d / "notes.md").write_text("x\n")
    _git(d, "add", "notes.md")
    assert _git(d, "commit", "-q", "-m", "suppression", check=False).returncode != 0
    assert _git(d, "log", "--oneline").stdout.count("\n") == n

    _git(d, "reset", "-q", "--hard")
    _ecrire_protocole(d, [v10, v11])
    _git(d, "add", ".")
    r = _git(d, "commit", "-q", "-m", "amendement 1.1", check=False)
    assert r.returncode == 0, r.stdout + r.stderr


def test_historique_protocole_modifie(depot: Path):
    v10 = dict(ENTREE_PROTOCOLE)
    _ecrire_protocole(depot, [v10])
    _git(depot, "add", ".")
    _git(depot, "commit", "-q", "-m", "protocole 1.0")
    _ecrire_protocole(depot, [v10, {**v10, "version": "1.1", "sha256": "c" * 64}])
    _git(depot, "commit", "-q", "-am", "amendement")
    assert _script(depot, "--historique").returncode == 0
    # Une branche réécrit l'entrée 1.0 (hook contourné) : l'historique la détecte.
    _git(depot, "checkout", "-q", "-b", "autre")
    _ecrire_protocole(depot, [{**v10, "sha256": "b" * 64}])
    _git(depot, "commit", "-q", "-am", "réécriture")
    _git(depot, "checkout", "-q", "main")
    r = _script(depot, "--historique")
    assert r.returncode == 1
    assert "ajout seul" in r.stderr


def test_hook_refuse_le_push_si_historique_fautif(depot_avec_hooks: Path, tmp_path: Path):
    d = depot_avec_hooks
    distant = tmp_path / "distant.git"
    _git(tmp_path, "init", "-q", "--bare", str(distant))
    _git(d, "remote", "add", "origin", str(distant))
    r = _git(d, "push", "-q", "origin", "main", check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    # Un commit fautif fait en contournant le hook de commit doit bloquer le push.
    (d / "fuite.npy").write_bytes(b"\x93NUMPY")
    _git(d, "add", "-f", "fuite.npy")
    _git(d, "commit", "-q", "--no-verify", "-m", "contournement")
    r = _git(d, "push", "-q", "origin", "main", check=False)
    assert r.returncode != 0
    assert "fuite" not in _git(distant, "log", "--all", "--stat").stdout


def test_le_depot_lui_meme_est_propre():
    """Fichiers suivis, historique, et fichiers nouveaux non ignorés."""
    nouveaux = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"],
        cwd=RACINE,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "--arbre", "--historique", *nouveaux],
        cwd=RACINE,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
