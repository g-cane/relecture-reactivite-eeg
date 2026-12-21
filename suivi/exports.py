"""Lecture des exports de l'application (§ 6.7 et § 7), commune à ``suivi.py``,
``discordances.py`` et ``lever_aveugle.py``.

Les exports sont cumulatifs : pour un même lecteur et un même paquet, le dernier
(le plus long) contient tout. Chaque export est vérifié par ``chaine.py`` (chaîne,
tête, ``n_entrees``, rejeu), et chacun doit prolonger le précédent.

Aucune lecture de la clé : un export ne contient que des identifiants aléatoires et
des réponses.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from suivi.chaine import lire, rejouer, verifier_export, verifier_suite
from suivi.portion import portions


class ErreurExports(ValueError):
    """Exports absents, altérés, incomplets ou étrangers au paquet attendu."""


@dataclass
class ExportLu:
    chemin: Path
    contenu: dict[str, Any]
    erreurs: list[str]

    @property
    def nom(self) -> str:
        return self.chemin.name


@dataclass
class Lecture:
    """Tous les exports d'un lecteur pour un paquet."""

    lecteur: str
    id_paquet: str
    phase: int
    sha256_paquet: str
    exports: list[ExportLu]
    erreurs: list[str] = field(default_factory=list)

    @property
    def final(self) -> ExportLu:
        return self.exports[-1]

    @property
    def journal(self) -> list[dict[str, Any]]:
        return list(self.final.contenu.get("journal") or [])

    @property
    def integre(self) -> bool:
        return not self.erreurs

    @property
    def reponses(self) -> list[dict[str, Any]]:
        """Réponses en vigueur (rejeu du journal du dernier export), par rang, avec la
        portion de la fenêtre réellement affichée (``vu_avant_s``, ``vu_apres_s``) et la
        base de temps finale en mm/s (``mm_par_s_final``, depuis 1.0.0-rc4)."""
        journal = self.journal
        vu = portions(journal)
        rien = {"vu_avant_s": 0.0, "vu_apres_s": 0.0}
        return [
            {**r, **vu.get(int(r["rang"]), rien), "mm_par_s_final": _mm_par_s(r)}
            for r in rejouer(journal).values()
        ]

    @property
    def complet(self) -> bool:
        """Vrai si la dernière présentation du plan a été validée (fin de plan)."""
        return any(
            e.get("type") == "fin_bloc" and e.get("details", {}).get("fin_plan") is True
            for e in self.journal
        )

    @property
    def blocs_termines(self) -> list[int]:
        return sorted(
            {
                int(e["details"]["bloc"])
                for e in self.journal
                if e.get("type") == "fin_bloc" and not e["details"].get("entrainement")
            }
        )

    @property
    def derniere_activite_ms(self) -> int | None:
        h = [int(e["horodatage_ms"]) for e in self.journal if "horodatage_ms" in e]
        return max(h) if h else None


def _mm_par_s(r: dict[str, Any]) -> float | str:
    """Base de temps finale (mm/s) ; vide pour les réponses d'avant 1.0.0-rc4."""
    v = r.get("mm_par_s_final_milliemes")
    return "" if v is None else round(int(v) / 1000, 3)


def sha256_fichier(chemin: Path) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def charger(sources: list[Path]) -> list[ExportLu]:
    """Exports d'une liste de fichiers ou de dossiers (``export_*.json``, sous-dossiers compris)."""
    fichiers: list[Path] = []
    for s in sources:
        s = Path(s)
        fichiers += sorted(s.rglob("export_*.json")) if s.is_dir() else [s]
    lus = []
    for f in fichiers:
        try:
            contenu = lire(f)
        except (OSError, ValueError) as e:
            lus.append(ExportLu(f, {}, [f"illisible : {e}"]))
            continue
        if not isinstance(contenu, dict):
            lus.append(ExportLu(f, {}, ["contenu inattendu"]))
            continue
        lus.append(ExportLu(f, contenu, verifier_export(contenu)))
    return lus


def regrouper(lus: list[ExportLu]) -> tuple[list[Lecture], list[ExportLu]]:
    """Lectures (par lecteur et paquet) des exports lisibles, et exports illisibles."""
    illisibles = [x for x in lus if not x.contenu]
    groupes: dict[tuple, list[ExportLu]] = {}
    for x in lus:
        if x.contenu:
            groupes.setdefault((x.contenu.get("lecteur"), x.contenu.get("id_paquet")), []).append(x)
    suites = verifier_suite([(x.nom, x.contenu) for x in lus if x.contenu])
    lectures = []
    for (lecteur, id_paquet), membres in sorted(groupes.items(), key=lambda kv: str(kv[0])):
        membres.sort(
            key=lambda m: (len(m.contenu.get("journal") or []), str(m.contenu.get("exporte_le")))
        )
        erreurs = [f"{m.nom} : {e}" for m in membres for e in m.erreurs]
        erreurs += suites.get((lecteur, id_paquet), [])
        dernier = membres[-1].contenu
        lectures.append(
            Lecture(
                lecteur=str(lecteur),
                id_paquet=str(id_paquet),
                phase=int(dernier.get("phase") or 0),
                sha256_paquet=str(dernier.get("sha256_paquet")),
                exports=membres,
                erreurs=erreurs,
            )
        )
    return lectures, illisibles


def lecture_du_paquet(lectures: list[Lecture], lecteur: str, sha256_paquet: str) -> Lecture:
    """La lecture d'un lecteur pour le paquet d'empreinte donnée ; refus si elle manque
    ou si elle n'est pas intègre."""
    trouvees = [x for x in lectures if x.lecteur == lecteur and x.sha256_paquet == sha256_paquet]
    if not trouvees:
        raise ErreurExports(f"{lecteur} : aucun export du paquet attendu")
    if len(trouvees) > 1:
        raise ErreurExports(f"{lecteur} : exports de plusieurs lectures du même paquet")
    x = trouvees[0]
    if not x.integre:
        raise ErreurExports(
            f"{lecteur} : exports non intègres\n" + "\n".join(f"  - {e}" for e in x.erreurs)
        )
    return x
