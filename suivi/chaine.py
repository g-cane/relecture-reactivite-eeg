"""Chaîne d'empreintes du journal et vérification des exports (§ 6.7 et § 7).

Mêmes règles que l'application (``web/src/journal/canonique.ts`` et ``chaine.ts``) :

- JSON canonique : clés triées, séparateurs « , » et « : » sans espace, UTF-8 sans
  échappement des caractères non ASCII ; nombres entiers seulement ; clés en
  lettres ASCII, chiffres et « _ » ;
- empreinte d'une entrée : SHA-256 (hexadécimal) du JSON canonique de l'entrée privée
  de son champ ``empreinte`` ; la première entrée a pour ``empreinte_precedente``
  64 zéros ;
- les réponses se reconstruisent à partir du seul journal : la dernière
  ``validation`` de chaque rang, sauf si une ``reouverture`` l'a suivie ;
- les exports sont cumulatifs : parmi plusieurs exports d'un même lecteur et d'un
  même paquet, rangés par nombre d'entrées, chacun prolonge le précédent (son
  journal commence par tout le journal du précédent).

Usage : python suivi/chaine.py <fichier.json> [...]
(un export, ou une liste d'entrées du journal ; code de sortie 1 si une erreur est trouvée)
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

EMPREINTE_ORIGINE = "0" * 64
FORMAT_EXPORT = "relecture-export-1"
CHAMPS_ENTREE = (
    "n",
    "session",
    "horodatage_ms",
    "t_mono_ms",
    "type",
    "details",
    "empreinte_precedente",
    "empreinte",
)
ENTIER_MAX = 2**53 - 1
_CLE = re.compile(r"[A-Za-z0-9_]+")


class ErreurCanonique(ValueError):
    pass


def _controler(v: Any) -> None:
    if v is None or isinstance(v, bool):
        return
    if isinstance(v, int):
        if abs(v) > ENTIER_MAX:
            raise ErreurCanonique(f"entier hors des bornes : {v}")
        return
    if isinstance(v, float):
        raise ErreurCanonique(f"nombre non entier : {v}")
    if isinstance(v, str):
        try:
            v.encode("utf-8")
        except UnicodeEncodeError as e:
            raise ErreurCanonique("chaîne Unicode mal formée") from e
        return
    if isinstance(v, Mapping):
        for k, x in v.items():
            if not isinstance(k, str) or not _CLE.fullmatch(k):
                raise ErreurCanonique(f"clé non admise : {k!r}")
            _controler(x)
        return
    if isinstance(v, list | tuple):
        for x in v:
            _controler(x)
        return
    raise ErreurCanonique(f"type non admis : {type(v).__name__}")


def canonique(obj: Any) -> bytes:
    """Octets du JSON canonique de ``obj`` (identiques à ceux de l'application)."""
    _controler(obj)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def empreinte(entree: Mapping[str, Any]) -> str:
    """SHA-256 hexadécimal de l'entrée privée de son champ ``empreinte``."""
    sans = {k: v for k, v in entree.items() if k != "empreinte"}
    return hashlib.sha256(canonique(sans)).hexdigest()


def sceller(entree: Mapping[str, Any]) -> dict[str, Any]:
    e = dict(entree)
    e["empreinte"] = empreinte(e)
    return e


def verifier_chaine(entrees: Sequence[Mapping[str, Any]]) -> list[str]:
    """Erreurs de la chaîne (liste vide si elle est intègre)."""
    erreurs: list[str] = []
    precedente = EMPREINTE_ORIGINE
    for i, e in enumerate(entrees):
        if not isinstance(e, Mapping) or sorted(e) != sorted(CHAMPS_ENTREE):
            erreurs.append(f"entrée {i} : champs inattendus")
            precedente = e.get("empreinte", "") if isinstance(e, Mapping) else ""
            continue
        if e["n"] != i:
            erreurs.append(f"entrée {i} : numéro {e['n']} au lieu de {i}")
        if e["empreinte_precedente"] != precedente:
            erreurs.append(f"entrée {i} : chaînage rompu")
        try:
            attendue = empreinte(e)
        except ErreurCanonique:
            erreurs.append(f"entrée {i} : contenu non canonique")
            attendue = ""
        if attendue != e["empreinte"]:
            erreurs.append(f"entrée {i} : empreinte incorrecte")
        precedente = e["empreinte"]
    if entrees and isinstance(entrees[0], Mapping) and entrees[0].get("type") != "ouverture":
        erreurs.append("la chaîne ne commence pas par une entrée d'ouverture")
    return erreurs


def tete(entrees: Sequence[Mapping[str, Any]]) -> str:
    return str(entrees[-1]["empreinte"]) if entrees else EMPREINTE_ORIGINE


def rejouer(entrees: Sequence[Mapping[str, Any]]) -> dict[int, dict[str, Any]]:
    """Réponses en vigueur d'après le journal, par rang."""
    reponses: dict[int, dict[str, Any]] = {}
    for e in entrees:
        if e["type"] == "validation":
            r = e["details"]["reponse"]
            reponses[int(r["rang"])] = r
        elif e["type"] == "reouverture":
            reponses.pop(int(e["details"]["rang"]), None)
    return dict(sorted(reponses.items()))


def _details(entrees: Sequence[Mapping[str, Any]], type_: str) -> list[Mapping[str, Any]]:
    return [e["details"] for e in entrees if e.get("type") == type_]


def verifier_export(export: Mapping[str, Any]) -> list[str]:
    """Erreurs d'un export de l'application (liste vide s'il est intègre)."""
    if export.get("format") != FORMAT_EXPORT:
        return [f"format inconnu : {export.get('format')!r}"]
    journal = export.get("journal")
    if not isinstance(journal, list):
        return ["journal absent"]
    erreurs = verifier_chaine(journal)
    if export.get("n_entrees") != len(journal):
        erreurs.append("n_entrees ne correspond pas au journal")
    if export.get("empreinte_tete") != tete(journal):
        erreurs.append("empreinte de tête incorrecte")
    if erreurs:
        return erreurs
    ouvertures = _details(journal, "ouverture")
    for o in ouvertures:
        for champ in ("lecteur", "id_paquet"):
            if o.get(champ) != export.get(champ):
                erreurs.append(f"{champ} de l'export différent de celui du journal")
    empreintes = {d.get("sha256_paquet") for d in _details(journal, "empreinte_paquet")}
    if empreintes and empreintes != {export.get("sha256_paquet")}:
        erreurs.append("sha256_paquet de l'export différent de celui du journal")
    rejeu = list(rejouer(journal).values())
    reponses = sorted(export.get("reponses") or [], key=lambda r: r.get("rang", 0))
    if rejeu != reponses:
        erreurs.append("les réponses ne correspondent pas au rejeu du journal")
    elif any(r.get("sha256_paquet") != export.get("sha256_paquet") for r in reponses):
        erreurs.append("sha256_paquet d'une réponse différent de celui de l'export")
    return erreurs


def verifier_suite(exports: Sequence[tuple[str, Mapping[str, Any]]]) -> dict[tuple, list[str]]:
    """Exports nommés, regroupés par (lecteur, id_paquet) : dans chaque groupe,
    rangé par nombre d'entrées puis date d'export, chaque export prolonge le
    précédent. Renvoie, pour chaque groupe d'au moins deux exports, ses erreurs."""
    groupes: dict[tuple, list[tuple[str, Mapping[str, Any]]]] = {}
    for nom, x in exports:
        groupes.setdefault((x.get("lecteur"), x.get("id_paquet")), []).append((nom, x))
    resultats: dict[tuple, list[str]] = {}
    for cle, membres in groupes.items():
        if len(membres) < 2:
            continue
        membres.sort(key=lambda m: (len(m[1].get("journal") or []), str(m[1].get("exporte_le"))))
        erreurs: list[str] = []
        for (nom_a, a), (nom_b, b) in zip(membres, membres[1:], strict=False):
            ja, jb = a.get("journal") or [], b.get("journal") or []
            if list(jb[: len(ja)]) != list(ja):
                erreurs.append(f"{nom_b} ne prolonge pas {nom_a}")
            if a.get("sha256_paquet") != b.get("sha256_paquet"):
                erreurs.append(f"{nom_b} et {nom_a} : sha256_paquet différents")
        resultats[cle] = erreurs
    return resultats


def lire(chemin: Path) -> Any:
    return json.loads(Path(chemin).read_text(encoding="utf-8"))


def verifier_fichier(chemin: Path) -> list[str]:
    try:
        contenu = lire(chemin)
    except (OSError, ValueError) as e:
        return [f"illisible : {e}"]
    if isinstance(contenu, list):
        return verifier_chaine(contenu)
    if isinstance(contenu, dict):
        return verifier_export(contenu)
    return ["contenu inattendu"]


def main(argv: list[str] | None = None) -> int:
    fichiers = sys.argv[1:] if argv is None else argv
    if not fichiers:
        print("usage : python suivi/chaine.py <fichier.json> [...]", file=sys.stderr)
        return 2
    code = 0
    exports: list[tuple[str, Mapping[str, Any]]] = []
    for f in fichiers:
        erreurs = verifier_fichier(Path(f))
        nom = Path(f).name
        if erreurs:
            code = 1
            print(f"{nom} : {len(erreurs)} erreur(s)")
            for e in erreurs:
                print(f"  - {e}")
        else:
            print(f"{nom} : intègre")
            contenu = lire(Path(f))
            if isinstance(contenu, dict):
                exports.append((nom, contenu))
    effectifs = Counter((x.get("lecteur"), x.get("id_paquet")) for _, x in exports)
    for cle, erreurs in verifier_suite(exports).items():
        suite = f"suite {cle[0]}, paquet {cle[1]}"
        if erreurs:
            code = 1
            print(f"{suite} : {len(erreurs)} erreur(s)")
            for e in erreurs:
                print(f"  - {e}")
        else:
            print(f"{suite} : {effectifs[cle]} exports, chacun prolonge le précédent")
    return code


if __name__ == "__main__":
    sys.exit(main())
