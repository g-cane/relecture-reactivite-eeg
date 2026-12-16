#!/usr/bin/env python3
"""Garde-fou : vérifie qu'aucune donnée n'entre dans le dépôt.

Utilisé par le hook pre-commit (au commit et au push) et par la CI.
Bibliothèque standard seulement, pour tourner partout sans installation.

Modes :
  verifier_absence_donnees.py FICHIER...   fichiers donnés (hook pre-commit)
  verifier_absence_donnees.py --arbre      tous les fichiers suivis par git
  verifier_absence_donnees.py --historique tous les fichiers de tout l'historique

Règles (CAHIER_DES_CHARGES.md, § 8) :
  - extensions de données interdites ;
  - noms de fichiers interdits (exports, configuration locale, secrets) ;
  - taille maximale de 1 Mo ;
  - aucun code patient (motifs RC, PT, NEU suivis de chiffres) ;
  - engagements/*.json : uniquement des empreintes, selon un schéma strict ;
  - engagements/protocole.json : liste en ajout seul (au commit : par rapport à
    HEAD ; avec --historique : chaque commit par rapport au précédent).

Les messages ne recopient jamais le contenu fautif : seulement le chemin
(motifs masqués), le numéro de ligne et la règle enfreinte.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import PurePosixPath

TAILLE_MAX_OCTETS = 1_000_000  # 1 Mo

EXTENSIONS_INTERDITES = frozenset(
    {
        ".edf", ".bdf", ".fif", ".h5", ".hdf5", ".npz", ".npy", ".mat",
        ".csv", ".tsv", ".xlsx", ".xls", ".relec", ".db", ".sqlite",
        ".sqlite3", ".parquet", ".feather", ".pkl", ".pickle",
    }
)  # fmt: skip

# Motifs de nom (comparés au nom de base, en minuscules).
NOMS_INTERDITS = (
    "export_*.json",
    "config_local.yaml",
    "config_local.yml",
    "graine",
    "graine*.txt",
    "mots_de_passe*",
    "table_correspondance_*",
    "cle_segments*",
    "cache_signaux*",
    "releve_*",
    ".env",
    ".env.*",
)

# Dossiers interdits (n'importe quel composant du chemin, en minuscules).
DOSSIERS_INTERDITS = frozenset({"relecture_secret", "prep_secret", "donnees", "resultats"})

# Codes patients : sensibles à la casse et non précédés d'une lettre,
# pour attraper un code précédé d'un tiret bas sans attraper « SCRIPT2 ».
MOTIFS_CODES = (
    ("code RC", re.compile(rb"(?<![A-Za-z])RC\d{3}")),
    ("code PT", re.compile(rb"(?<![A-Za-z])PT\d+")),
    ("code NEU", re.compile(rb"(?<![A-Za-z])NEU\d+")),
)
MOTIFS_CODES_TEXTE = tuple(re.compile(m.pattern.decode("ascii")) for _, m in MOTIFS_CODES)

# Dans package-lock.json, les empreintes base64 (« integrity ») et les URL
# (« resolved ») contiennent par hasard des suites de ce type : on les retire
# avant l'analyse. Tout le reste du fichier est contrôlé.
_LOCK_CHAMPS_IGNORES = re.compile(rb'"(?:integrity|resolved)"\s*:\s*"[^"]*"')

# Schéma des engagements : uniquement des empreintes et quelques métadonnées.
_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX40 = re.compile(r"[0-9a-f]{40}")
_VERSION = re.compile(r"v?\d+\.\d+(?:\.\d+)?(?:[-+][0-9A-Za-z.]+)?")
_DATE_ISO = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?"
)
_CLE = re.compile(r"[a-z][a-z0-9_]{0,63}")
CLES_DATE = frozenset({"date", "horodatage"})
CLES_VERSION = frozenset({"version_code", "version_app", "version_format"})
CLES_COMMIT = frozenset({"commit"})
ALGORITHMES = frozenset({"sha256", "SHA-256"})
FICHIERS_ENGAGEMENTS_PERMIS = frozenset({"README.md", ".gitkeep"})

# engagements/protocole.json : liste en ajout seul d'entrées à quatre champs.
CHEMIN_PROTOCOLE = "engagements/protocole.json"
CLES_PROTOCOLE = frozenset({"version", "date", "nom_fichier", "sha256"})
VERSION_PROTOCOLE = re.compile(r"\d{1,3}\.\d{1,3}")
NOM_FICHIER_PROTOCOLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}\.[pP][dD][fF]")


@dataclass(frozen=True)
class Violation:
    chemin: str
    regle: str
    ligne: int | None = None

    def __str__(self) -> str:
        ou = masquer(self.chemin)
        if self.ligne is not None:
            ou += f":{self.ligne}"
        return f"{ou} : {self.regle}"


def masquer(texte: str) -> str:
    """Masque les codes patients dans un texte destiné à être affiché."""
    for motif in MOTIFS_CODES_TEXTE:
        texte = motif.sub("[masqué]", texte)
    return texte


def verifier_nom(chemin: str) -> list[Violation]:
    p = PurePosixPath(chemin)
    nom = p.name.lower()
    violations: list[Violation] = []
    if p.suffix.lower() in EXTENSIONS_INTERDITES:
        violations.append(Violation(chemin, f"extension interdite ({p.suffix.lower()})"))
    for motif in NOMS_INTERDITS:
        if fnmatch.fnmatchcase(nom, motif):
            violations.append(Violation(chemin, f"nom de fichier interdit ({motif})"))
            break
    for dossier in p.parts[:-1]:
        if dossier.lower() in DOSSIERS_INTERDITS:
            violations.append(Violation(chemin, f"dossier interdit ({dossier.lower()}/)"))
            break
    for motif in MOTIFS_CODES_TEXTE:
        if motif.search(chemin):
            violations.append(Violation(chemin, "code patient dans le chemin"))
            break
    return violations


def verifier_contenu(chemin: str, contenu: bytes) -> list[Violation]:
    violations: list[Violation] = []
    if len(contenu) > TAILLE_MAX_OCTETS:
        violations.append(Violation(chemin, f"fichier de plus de 1 Mo ({len(contenu)} octets)"))
    a_analyser = contenu
    if PurePosixPath(chemin).name == "package-lock.json":
        a_analyser = _LOCK_CHAMPS_IGNORES.sub(b'""', contenu)
    for nom_regle, motif in MOTIFS_CODES:
        for m in motif.finditer(a_analyser):
            ligne = a_analyser.count(b"\n", 0, m.start()) + 1
            violations.append(Violation(chemin, nom_regle, ligne))
    if est_engagement(chemin):
        violations.extend(verifier_engagement(chemin, contenu))
    return violations


def est_engagement(chemin: str) -> bool:
    parts = PurePosixPath(chemin).parts
    return len(parts) >= 2 and parts[0] == "engagements"


def verifier_engagement(chemin: str, contenu: bytes) -> list[Violation]:
    p = PurePosixPath(chemin)
    if p.name in FICHIERS_ENGAGEMENTS_PERMIS and len(p.parts) == 2:
        return []
    if len(p.parts) != 2 or p.suffix != ".json":
        return [Violation(chemin, "engagements/ n'admet que des fichiers .json à sa racine")]
    try:
        donnees = json.loads(contenu.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return [Violation(chemin, "engagement : JSON illisible")]
    if p.as_posix() == CHEMIN_PROTOCOLE:
        return [Violation(chemin, f"engagement : {e}") for e in erreurs_protocole(donnees)]
    if not isinstance(donnees, dict):
        return [Violation(chemin, "engagement : un objet JSON est attendu")]
    erreurs: list[str] = []
    _valider_noeud(donnees, None, "", erreurs)
    return [Violation(chemin, f"engagement : {e}") for e in erreurs]


def erreurs_protocole(donnees: object) -> list[str]:
    """Schéma de engagements/protocole.json : une liste d'objets
    {version, date, nom_fichier, sha256}, versions toutes différentes."""
    if not isinstance(donnees, list):
        return ["une liste JSON est attendue"]
    erreurs: list[str] = []
    versions: set[str] = set()
    for i, e in enumerate(donnees):
        ou = f"[{i}]"
        if not isinstance(e, dict) or set(e) != CLES_PROTOCOLE:
            erreurs.append(f"{ou} : champs attendus version, date, nom_fichier, sha256")
            continue
        v, d, n, h = e["version"], e["date"], e["nom_fichier"], e["sha256"]
        if not isinstance(v, str) or not VERSION_PROTOCOLE.fullmatch(v):
            erreurs.append(f"{ou}.version : format X.Y attendu")
        elif v in versions:
            erreurs.append(f"{ou}.version : version en double")
        else:
            versions.add(v)
        if not isinstance(d, str) or not _DATE_ISO.fullmatch(d):
            erreurs.append(f"{ou}.date : date ISO 8601 attendue")
        if not isinstance(n, str) or not NOM_FICHIER_PROTOCOLE.fullmatch(n):
            erreurs.append(f"{ou}.nom_fichier : nom de fichier .pdf simple attendu")
        if not isinstance(h, str) or not _HEX64.fullmatch(h):
            erreurs.append(f"{ou}.sha256 : empreinte SHA-256 attendue")
    return erreurs


def prolonge(avant: bytes | None, apres: bytes | None) -> bool:
    """Vrai si la liste « apres » commence par toute la liste « avant »
    (ajout seul) ; une liste absente vaut une liste vide."""
    try:
        a = json.loads(avant) if avant else []
        b = json.loads(apres) if apres is not None else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(a, list):
        return True  # l'état précédent était déjà refusé par le schéma
    return isinstance(b, list) and b[: len(a)] == a


def _valider_noeud(valeur: object, cle: str | None, ou: str, erreurs: list[str]) -> None:
    if isinstance(valeur, dict):
        for k, v in valeur.items():
            if not isinstance(k, str) or not _CLE.fullmatch(k):
                erreurs.append(f"clé non permise à {ou or 'la racine'}")
                continue
            _valider_noeud(v, k, f"{ou}.{k}" if ou else k, erreurs)
        return
    if isinstance(valeur, list):
        for i, v in enumerate(valeur):
            _valider_noeud(v, cle, f"{ou}[{i}]", erreurs)
        return
    if isinstance(valeur, bool) or valeur is None:
        erreurs.append(f"{ou} : valeur non permise")
        return
    if isinstance(valeur, int):
        if cle == "phase" and valeur in (1, 2):
            return
        erreurs.append(f"{ou} : nombre non permis")
        return
    if isinstance(valeur, str):
        if _HEX64.fullmatch(valeur):
            return
        if cle in CLES_DATE and _DATE_ISO.fullmatch(valeur):
            return
        if cle in CLES_VERSION and _VERSION.fullmatch(valeur):
            return
        if cle in CLES_COMMIT and _HEX40.fullmatch(valeur):
            return
        if cle == "algorithme" and valeur in ALGORITHMES:
            return
        erreurs.append(f"{ou} : seules des empreintes SHA-256 sont permises")
        return
    erreurs.append(f"{ou} : type non permis")


# --------------------------------------------------------------------------
# Sources des fichiers


def _git(*args: str, entree: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], input=entree, check=True, capture_output=True).stdout


def _contenu_git(objet: str) -> bytes | None:
    r = subprocess.run(["git", "cat-file", "blob", objet], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def verifier_protocole_index() -> list[Violation]:
    """Au commit : la version indexée prolonge celle de HEAD."""
    avant = _contenu_git(f"HEAD:{CHEMIN_PROTOCOLE}")
    if avant is None:
        return []
    if prolonge(avant, _contenu_git(f":{CHEMIN_PROTOCOLE}")):
        return []
    return [Violation(CHEMIN_PROTOCOLE, "entrée existante modifiée ou supprimée (ajout seul)")]


def verifier_protocole_historique() -> list[Violation]:
    """Chaque commit qui touche protocole.json prolonge la version précédente
    (parents réécrits par git sur ce seul chemin), dans toutes les branches."""
    lignes = _git("rev-list", "--all", "--parents", "--", CHEMIN_PROTOCOLE).decode().splitlines()
    violations: list[Violation] = []
    for ligne in lignes:
        commit, *parents = ligne.split()
        apres = _contenu_git(f"{commit}:{CHEMIN_PROTOCOLE}")
        for parent in parents or [None]:
            avant = _contenu_git(f"{parent}:{CHEMIN_PROTOCOLE}") if parent else None
            if not prolonge(avant, apres):
                violations.append(
                    Violation(
                        CHEMIN_PROTOCOLE,
                        f"entrée modifiée ou supprimée au commit {commit[:12]} (ajout seul)",
                    )
                )
    return violations


def verifier_fichiers(chemins: list[str]) -> list[Violation]:
    violations: list[Violation] = []
    for chemin in chemins:
        chemin_posix = PurePosixPath(chemin.replace("\\", "/")).as_posix()
        violations.extend(verifier_nom(chemin_posix))
        try:
            with open(chemin, "rb") as f:
                contenu = f.read()
        except (FileNotFoundError, IsADirectoryError):
            continue  # fichier supprimé dans ce commit
        violations.extend(verifier_contenu(chemin_posix, contenu))
    return violations


def verifier_arbre() -> list[Violation]:
    sortie = _git("ls-files", "-z")
    chemins = [c for c in sortie.decode("utf-8").split("\0") if c]
    return verifier_fichiers(chemins)


def verifier_historique() -> list[Violation]:
    """Chaque version de chaque fichier, dans toutes les branches et tags."""
    objets = _git("rev-list", "--objects", "--all").decode("utf-8").splitlines()
    chemins_par_blob: dict[str, set[str]] = {}
    for ligne in objets:
        sha, _, chemin = ligne.partition(" ")
        if chemin:
            chemins_par_blob.setdefault(sha, set()).add(chemin)
    if not chemins_par_blob:
        return []
    types = _git(
        "cat-file", "--batch-check=%(objectname) %(objecttype)",
        entree="\n".join(chemins_par_blob).encode() + b"\n",
    ).decode().splitlines()  # fmt: skip
    blobs = [t.split()[0] for t in types if t.split()[1] == "blob"]

    violations: set[Violation] = set()
    for chemins in chemins_par_blob.values():
        for chemin in chemins:
            violations.update(verifier_nom(chemin))
    sortie = _git("cat-file", "--batch", entree="\n".join(blobs).encode() + b"\n")
    pos = 0
    for sha in blobs:
        fin_entete = sortie.index(b"\n", pos)
        taille = int(sortie[pos:fin_entete].split()[2])
        contenu = sortie[fin_entete + 1 : fin_entete + 1 + taille]
        pos = fin_entete + 1 + taille + 1
        for chemin in chemins_par_blob[sha]:
            violations.update(verifier_contenu(chemin, contenu))
    return sorted(violations, key=lambda v: (v.chemin, v.ligne or 0, v.regle))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("fichiers", nargs="*", help="fichiers à vérifier")
    parser.add_argument("--arbre", action="store_true", help="tous les fichiers suivis")
    parser.add_argument("--historique", action="store_true", help="tout l'historique git")
    args = parser.parse_args(argv)

    violations: list[Violation] = []
    violations.extend(verifier_fichiers(args.fichiers))
    if args.fichiers:  # hook de commit : même si le commit supprime le fichier
        violations.extend(verifier_protocole_index())
    if args.arbre:
        violations.extend(verifier_arbre())
    if args.historique:
        violations.extend(verifier_historique())
        violations.extend(verifier_protocole_historique())

    if violations:
        print("REFUSÉ : données ou fichiers interdits détectés.", file=sys.stderr)
        for v in dict.fromkeys(violations):
            print(f"  - {v}", file=sys.stderr)
        print(
            "Rien de ceci ne doit entrer dans le dépôt (CLAUDE.md, CAHIER_DES_CHARGES.md § 8).\n"
            "Ne contournez pas ce contrôle : retirez le fichier ou le contenu fautif.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
