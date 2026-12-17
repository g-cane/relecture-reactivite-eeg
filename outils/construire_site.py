#!/usr/bin/env python3
"""Construit le site GitHub Pages : une copie figée de l'application par tag ``v*``.

Chaque version est construite à partir de son tag, dans un ``git worktree``
temporaire (``npm ci``, ``npm run build``, puis le guide du relecteur en PDF), et
copiée dans ``<sortie>/<tag>/``. Une page d'accueil liste les versions. Une
adresse versionnée ne change donc jamais une fois publiée.

Usage : construire_site.py [--sortie _site] [--tags v1.0 ...] [--installer-navigateur]

Sans ``--tags``, toutes les étiquettes ``v*`` du dépôt sont construites. Le site
ne contient que le build : code, guide et paquet de démonstration synthétique.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

RACINE_DEPOT = Path(__file__).resolve().parents[1]
MOTIF_TAG = re.compile(r"^v(\d+)\.(\d+)(?:\.(\d+))?(?:-rc(\d+))?$")
#: Fichiers admis dans une version publiée (chemins relatifs, motifs simples).
EXTENSIONS_ADMISES = frozenset({".html", ".js", ".css", ".pdf"})
FICHIERS_ADMIS = frozenset({"paquet_demo.relec"})
NOM_GUIDE_PDF = "guide_relecteur.pdf"
CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
STYLE = "body { font: 16px/1.5 system-ui, sans-serif; max-width: 40em; margin: 3em auto; }"


class ErreurSite(Exception):
    """Tag invalide, version incohérente ou build non conforme."""


def version_attendue(tag: str) -> str:
    """Version de ``web/package.json`` attendue pour un tag (v1.0-rc1 → 1.0.0-rc1)."""
    m = MOTIF_TAG.match(tag)
    if not m:
        raise ErreurSite(f"tag non reconnu : {tag} (attendu : v1.0, v1.0.1, v1.0-rc1…)")
    majeur, mineur, correctif, rc = m.groups()
    version = f"{majeur}.{mineur}.{correctif or 0}"
    return f"{version}-rc{rc}" if rc else version


def cle_tri(tag: str) -> tuple[int, int, int, int]:
    """Ordre des versions ; une version candidate précède la version finale."""
    m = MOTIF_TAG.match(tag)
    if not m:
        raise ErreurSite(f"tag non reconnu : {tag}")
    majeur, mineur, correctif, rc = m.groups()
    return (int(majeur), int(mineur), int(correctif or 0), int(rc) if rc else 10**6)


def controler_version(dossier: Path, tag: str) -> list[str]:
    """Écarts entre un build et ce qu'il doit contenir ; liste vide si conforme."""
    ecarts = []
    if not (dossier / "index.html").is_file():
        ecarts.append(f"{tag} : index.html absent")
    if not (dossier / NOM_GUIDE_PDF).is_file():
        ecarts.append(f"{tag} : {NOM_GUIDE_PDF} absent")
    for f in sorted(p for p in dossier.rglob("*") if p.is_file()):
        rel = PurePosixPath(f.relative_to(dossier).as_posix())
        if rel.name in FICHIERS_ADMIS and len(rel.parts) == 1:
            continue
        if rel.suffix not in EXTENSIONS_ADMISES:
            ecarts.append(f"{tag} : fichier non admis : {rel}")
    return ecarts


def page_accueil(tags: list[str]) -> str:
    """Page racine : la liste des versions, la plus récente en premier."""
    lignes = "\n".join(
        f'    <li><a href="./{html.escape(t)}/">{html.escape(t)}</a>'
        f' — <a href="./{html.escape(t)}/{NOM_GUIDE_PDF}">guide du relecteur (PDF)</a></li>'
        for t in sorted(tags, key=cle_tri, reverse=True)
    )
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="referrer" content="no-referrer">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Relecture de la réactivité EEG — versions</title>
<link rel="icon" href="data:,">
<style>{STYLE}</style>
</head>
<body>
<h1>Relecture de la réactivité EEG</h1>
<p>Utilisez <b>uniquement l'adresse de version</b> que l'investigateur vous a donnée.</p>
<ul>
{lignes}
</ul>
</body>
</html>
"""


def _lancer(commande: list[str], cwd: Path, env: dict[str, str] | None = None) -> None:
    print(f"  $ {' '.join(commande)}", flush=True)
    r = subprocess.run(commande, cwd=cwd, env=env, check=False)
    if r.returncode != 0:
        raise ErreurSite(f"échec ({r.returncode}) : {' '.join(commande)}")


def _git(*args: str) -> str:
    r = subprocess.run(
        ["git", *args], cwd=RACINE_DEPOT, capture_output=True, text=True, check=False
    )
    if r.returncode != 0:
        raise ErreurSite(f"git {' '.join(args)} : {r.stderr.strip()}")
    return r.stdout.strip()


def tags_du_depot() -> list[str]:
    return [t for t in _git("tag", "--list", "v*").splitlines() if t]


def construire_version(tag: str, sortie: Path, installer_navigateur: bool) -> None:
    attendue = version_attendue(tag)
    commit = _git("rev-list", "-n", "1", tag)
    npm = shutil.which("npm") or "npm"
    npx = shutil.which("npx") or "npx"
    node = shutil.which("node") or "node"
    with tempfile.TemporaryDirectory(prefix="site_") as tmp:
        arbre = Path(tmp) / tag
        _git("worktree", "add", "--detach", str(arbre), tag)
        try:
            web = arbre / "web"
            version = json.loads((web / "package.json").read_text(encoding="utf-8"))["version"]
            if version != attendue:
                raise ErreurSite(f"{tag} : web/package.json annonce {version}, attendu {attendue}")
            env = {**os.environ, "GITHUB_SHA": commit, "PYTHON": sys.executable}
            _lancer([npm, "ci", "--no-audit", "--no-fund"], web, env)
            if installer_navigateur:
                _lancer([npx, "playwright", "install", "chromium"], web, env)
            _lancer([npm, "run", "build"], web, env)
            _lancer([node, "scripts/guide_pdf.mjs"], web, env)
            ecarts = controler_version(web / "dist", tag)
            if ecarts:
                raise ErreurSite("\n".join(ecarts))
            shutil.copytree(web / "dist", sortie / tag)
        finally:
            _git("worktree", "remove", "--force", str(arbre))


def construire(sortie: Path, tags: list[str], installer_navigateur: bool = False) -> None:
    if not tags:
        raise ErreurSite("aucun tag v* à publier")
    for t in tags:
        version_attendue(t)  # refuse un tag mal formé avant toute construction
    if sortie.exists():
        if any(sortie.iterdir()):
            raise ErreurSite(f"le dossier de sortie n'est pas vide : {sortie}")
    sortie.mkdir(parents=True, exist_ok=True)
    for t in sorted(tags, key=cle_tri):
        print(f"Version {t} :", flush=True)
        construire_version(t, sortie, installer_navigateur)
    (sortie / "index.html").write_text(page_accueil(tags), encoding="utf-8")
    (sortie / ".nojekyll").write_text("", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Construction du site Pages (une version par tag).")
    p.add_argument("--sortie", type=Path, default=RACINE_DEPOT / "_site")
    p.add_argument("--tags", nargs="+", default=None, help="par défaut : tous les tags v*")
    p.add_argument(
        "--installer-navigateur",
        action="store_true",
        help="installer Chromium pour la version de Playwright de chaque tag (CI)",
    )
    args = p.parse_args(argv)
    try:
        tags = args.tags if args.tags is not None else tags_du_depot()
        construire(args.sortie.resolve(), tags, args.installer_navigateur)
    except ErreurSite as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 2
    print(f"Site construit : {args.sortie} ({len(tags)} version(s)).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
