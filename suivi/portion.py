"""Portion de la fenêtre réellement affichée, reconstituée depuis le journal (§ 7).

Pour chaque présentation (rang), ``vu_avant_s`` et ``vu_apres_s`` sont les secondes
de [−40 ; 0[ et de [0 ; 40] (fenêtre de ``config_lecture.yaml``) qui ont été
affichées au moins une fois, sur toutes les sessions : mesure de l'union des pages
affichées, intersectée avec chaque moitié.

Chaque page affichée se lit dans le journal :

- ``affichage`` : depuis la version 1.0.0-rc3, ``debut_ms`` et ``page_s`` ;
- ``navigation`` : ``debut_ms`` (toujours présent) ;
- ``longueur_page`` : ``page_s`` et, depuis la version 1.0.0-rc3, ``debut_ms``.

Pour les entrées plus anciennes, sans ``debut_ms``, la page est déduite des règles de
navigation de ces versions (``web/src/lecture/geometrie.ts`` et ``ecran.ts``) : à
l'ouverture d'une session, page de 10 s (``PAGE_DEFAUT_ANCIENS_S``, la page par défaut
d'alors ; depuis la version 1.0.0-rc3, chaque ``affichage`` porte sa page) ; la
longueur de page suit le lecteur d'un segment à l'autre dans la session ; un segment
s'ouvre sur la page centrée sur t = 0 ; un changement de longueur garde le centre de la
page ; le début de page est borné pour que la page reste dans la fenêtre ; un
verrouillage garde la page.

Aucune lecture de la clé.

Usage, depuis la racine du dépôt (contrôle d'un export) :
    python suivi/portion.py <export.json> [--regles [--page-defaut S]]
(``--regles`` : ignore ``debut_ms`` et ``page_s`` d'``affichage`` et de
``longueur_page``, et applique les règles de navigation, comme pour un ancien journal ;
``--page-defaut`` : page à l'ouverture d'une session, en s, 10 par défaut)
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from preparation.config import charger_lecture
from suivi.chaine import lire

#: Page par défaut (s) des versions dont les journaux n'ont pas ``page_s`` dans
#: ``affichage`` (avant 1.0.0-rc3) : seule utilisée par les règles de navigation.
PAGE_DEFAUT_ANCIENS_S = 10.0


@dataclass(frozen=True)
class Fenetre:
    """Fenêtre affichée (s, relative au marqueur) et page par défaut (s) d'une session
    dont l'``affichage`` ne porte pas ``page_s``."""

    debut_s: float
    fin_s: float
    page_defaut_s: float

    @classmethod
    def depuis_config(cls, lecture: Mapping[str, Any] | None = None) -> Fenetre:
        lecture = lecture if lecture is not None else charger_lecture()
        debut, fin = lecture["fenetre_affichee_s"]
        return cls(float(debut), float(fin), PAGE_DEFAUT_ANCIENS_S)

    def borner(self, debut_s: float, page_s: float) -> float:
        """Début de page borné : la page entière reste dans la fenêtre."""
        haut = max(self.debut_s, self.fin_s - page_s)
        return min(haut, max(self.debut_s, debut_s))

    def centre(self, page_s: float) -> float:
        """Début de la page centrée sur t = 0."""
        return self.borner(-page_s / 2, page_s)


def pages_affichees(
    journal: Iterable[Mapping[str, Any]], fenetre: Fenetre
) -> dict[int, list[tuple[float, float]]]:
    """Pages affichées par rang, dans l'ordre du journal : [(début, fin)] en s."""
    pages: dict[int, list[tuple[float, float]]] = {}
    session = None
    page = fenetre.page_defaut_s
    debut: float | None = None

    def noter(rang: Any) -> None:
        if debut is not None and rang is not None:
            pages.setdefault(int(rang), []).append((debut, debut + page))

    for e in journal:
        if e.get("session") != session:
            # Nouvelle session : réglages par défaut, aucun segment affiché.
            session = e.get("session")
            page = fenetre.page_defaut_s
            debut = None
        d = e.get("details") or {}
        t = e.get("type")
        if t == "affichage":
            page = float(d.get("page_s", page))
            debut = d["debut_ms"] / 1000 if "debut_ms" in d else fenetre.centre(page)
            noter(d.get("rang"))
        elif t == "navigation" and "debut_ms" in d:
            debut = d["debut_ms"] / 1000
            noter(d.get("rang"))
        elif t == "longueur_page" and "page_s" in d:
            nouvelle = float(d["page_s"])
            if "debut_ms" in d:
                debut = d["debut_ms"] / 1000
            elif debut is not None:
                debut = fenetre.borner(debut + page / 2 - nouvelle / 2, nouvelle)
            page = nouvelle
            noter(d.get("rang"))
        elif t in ("validation", "quitter"):
            debut = None
    return pages


def _union(intervalles: list[tuple[float, float]], a: float, b: float) -> float:
    """Mesure de l'union des intervalles, restreinte à [a ; b]."""
    morceaux = sorted((max(x, a), min(y, b)) for x, y in intervalles if min(y, b) > max(x, a))
    total, fin = 0.0, a
    for x, y in morceaux:
        if y > fin:
            total += y - max(x, fin)
            fin = y
    return total


def portions(
    journal: Iterable[Mapping[str, Any]], fenetre: Fenetre | None = None
) -> dict[int, dict[str, float]]:
    """Par rang : ``vu_avant_s`` (secondes de [début ; 0[ affichées) et ``vu_apres_s``
    (secondes de [0 ; fin] affichées), arrondies à la milliseconde."""
    fenetre = fenetre or Fenetre.depuis_config()
    return {
        rang: {
            "vu_avant_s": round(_union(p, fenetre.debut_s, 0.0), 3),
            "vu_apres_s": round(_union(p, 0.0, fenetre.fin_s), 3),
        }
        for rang, p in pages_affichees(journal, fenetre).items()
    }


def sans_debut_de_page(journal: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Copie du journal au format d'avant 1.0.0-rc3 : ``affichage`` sans ``debut_ms`` ni
    ``page_s``, ``longueur_page`` sans ``debut_ms``."""
    retires = {"affichage": ("debut_ms", "page_s"), "longueur_page": ("debut_ms",)}
    copie = []
    for e in journal:
        d = dict(e.get("details") or {})
        for k in retires.get(str(e.get("type")), ()):
            d.pop(k, None)
        copie.append({**e, "details": d})
    return copie


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Portion de la fenêtre affichée, par rang.")
    p.add_argument("export", type=Path)
    p.add_argument("--regles", action="store_true", help="règles de navigation seulement")
    p.add_argument(
        "--page-defaut",
        type=float,
        default=PAGE_DEFAUT_ANCIENS_S,
        help="page à l'ouverture d'une session (s), pour --regles",
    )
    args = p.parse_args(argv)
    contenu = lire(args.export)
    journal = contenu if isinstance(contenu, list) else contenu.get("journal") or []
    if args.regles:
        journal = sans_debut_de_page(journal)
    base = Fenetre.depuis_config()
    fenetre = Fenetre(base.debut_s, base.fin_s, args.page_defaut)
    for rang, v in portions(journal, fenetre).items():
        print(f"rang {rang} : {v['vu_avant_s']:g} s avant, {v['vu_apres_s']:g} s après")
    return 0


if __name__ == "__main__":
    sys.exit(main())
