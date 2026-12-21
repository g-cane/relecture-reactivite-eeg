"""Suivi de la progression des relecteurs (CAHIER_DES_CHARGES.md, § 7).

Lit tous les exports d'un dossier et écrit ``suivi_progression.html`` : pour chaque
lecteur et chaque paquet, les blocs terminés et la dernière activité, le temps actif
médian par segment, la répartition des réponses, la part d'artefacts et le contrôle
d'intégrité (chaîne valide, chaque export prolongeant le précédent). Elle indique
aussi la portion de la fenêtre réellement affichée (``suivi/portion.py``) : la part des
réponses pour lesquelles au moins ``SEUIL_COMPLET_S`` des 40 s qui suivent le marqueur
ont été affichées, et la liste des réponses validées après moins de ``SEUIL_BREF_S``.

Sans levée d'aveugle : seuls les exports sont lus, jamais la clé. Les segments
d'entraînement sont comptés à part.

Usage, depuis la racine du dépôt :
    python suivi/suivi.py <dossier_des_exports> [--sortie <fichier.html>]
(par défaut, le fichier HTML est écrit dans le dossier des exports, hors du dépôt)
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import statistics
import sys
from collections import Counter
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from preparation.config import dans_le_depot
from suivi.exports import ExportLu, Lecture, charger, regrouper

NOM_SORTIE = "suivi_progression.html"
REPONSES = ("oui", "non", "ininterpretable")
LIBELLES = {"oui": "Oui", "non": "Non", "ininterpretable": "Ininterprétable"}
#: Secondes après le marqueur affichées : au-delà, la fenêtre a été parcourue en entier ;
#: en deçà de SEUIL_BREF_S, la réponse est signalée.
SEUIL_COMPLET_S = 39.0
SEUIL_BREF_S = 30.0


def resume(x: Lecture) -> dict:
    """Indicateurs d'une lecture (hors entraînement), sans la clé."""
    etude = [r for r in x.reponses if not r.get("entrainement")]
    durees = [int(r["duree_active_ms"]) for r in etude if "duree_active_ms" in r]
    reps = Counter(str(r.get("reponse")) for r in etude)
    return {
        "lecteur": x.lecteur,
        "phase": x.phase,
        "id_paquet": x.id_paquet,
        "n_exports": len(x.exports),
        "integre": x.integre,
        "erreurs": x.erreurs,
        "complet": x.complet,
        "blocs_termines": x.blocs_termines,
        "derniere_activite_ms": x.derniere_activite_ms,
        "n_reponses": len(etude),
        "n_entrainement": len(x.reponses) - len(etude),
        "mediane_s": statistics.median(durees) / 1000 if durees else None,
        "reponses": {k: reps.get(k, 0) for k in REPONSES},
        "artefacts": sum(1 for r in etude if r.get("artefact")),
        "n_apres_complet": sum(1 for r in etude if r["vu_apres_s"] >= SEUIL_COMPLET_S),
        "brefs": [
            {
                "bloc": r.get("bloc"),
                "rang": r.get("rang"),
                "vu_avant_s": r["vu_avant_s"],
                "vu_apres_s": r["vu_apres_s"],
            }
            for r in etude
            if r["vu_apres_s"] < SEUIL_BREF_S
        ],
    }


def _date(ms: int | None) -> str:
    if ms is None:
        return "—"
    return dt.datetime.fromtimestamp(ms / 1000).strftime("%d/%m/%Y %H:%M")


def _pct(n: int, total: int) -> str:
    return f"{100 * n / total:.0f} %" if total else "—"


def _barre(reponses: dict[str, int]) -> str:
    total = sum(reponses.values())
    if not total:
        return ""
    parts = "".join(
        f'<span class="r-{k}" style="width:{100 * n / total:.2f}%" '
        f'title="{LIBELLES[k]} : {n}"></span>'
        for k, n in reponses.items()
        if n
    )
    return f'<div class="barre">{parts}</div>'


STYLE = """
body{font-family:system-ui,sans-serif;margin:24px;color:#222}
h1{font-size:20px}table{border-collapse:collapse;margin:12px 0}
th,td{border:1px solid #ccc;padding:6px 10px;text-align:left;vertical-align:top}
th{background:#f2f3f5}.ok{color:#196c2e;font-weight:600}.ko{color:#a11;font-weight:600}
.barre{display:flex;width:220px;height:14px;border:1px solid #999;margin-top:4px}
.barre span{display:block;height:100%}.r-oui{background:#3b6fd8}.r-non{background:#bbb}
.r-ininterpretable{background:#e2a23a}.legende span{display:inline-block;width:10px;height:10px;
margin:0 4px 0 12px}small{color:#555}
"""


def rendre(resumes: list[dict], illisibles: list[ExportLu], genere_le: dt.datetime) -> str:
    lignes = []
    for r in resumes:
        integrite = (
            '<span class="ok">intègre</span>'
            if r["integre"]
            else '<span class="ko">ERREUR</span><ul>'
            + "".join(f"<li>{html.escape(e)}</li>" for e in r["erreurs"])
            + "</ul>"
        )
        n = r["n_reponses"]
        reps = " · ".join(f"{LIBELLES[k]} {v} ({_pct(v, n)})" for k, v in r["reponses"].items())
        blocs = ", ".join(str(b) for b in r["blocs_termines"]) or "aucun"
        mediane = "—" if r["mediane_s"] is None else f"{r['mediane_s']:.0f} s"
        brefs = "".join(
            f"<li>bloc {b['bloc']}, rang {b['rang']} : {b['vu_apres_s']:.0f} s après, "
            f"{b['vu_avant_s']:.0f} s avant</li>"
            for b in r["brefs"]
        )
        vu = (
            f"{_pct(r['n_apres_complet'], n)} avec ≥ {SEUIL_COMPLET_S:.0f} s après"
            f"<br><small>{len(r['brefs'])} validée(s) avec moins de {SEUIL_BREF_S:.0f} s "
            f"après</small>" + (f"<ul>{brefs}</ul>" if brefs else "")
        )
        lignes.append(
            "<tr>"
            f"<td><b>{html.escape(r['lecteur'])}</b></td>"
            f"<td>{r['phase']}</td>"
            f"<td><code>{html.escape(r['id_paquet'])}</code></td>"
            f"<td>{integrite}<br><small>{r['n_exports']} export(s)</small></td>"
            f"<td>{blocs}{' — <b>terminé</b>' if r['complet'] else ''}</td>"
            f"<td>{_date(r['derniere_activite_ms'])}</td>"
            f"<td>{n}<br><small>+ {r['n_entrainement']} d'entraînement</small></td>"
            f"<td>{mediane}</td>"
            f"<td>{reps}{_barre(r['reponses'])}</td>"
            f"<td>{r['artefacts']} ({_pct(r['artefacts'], n)})</td>"
            f"<td>{vu}</td>"
            "</tr>"
        )
    illis = ""
    if illisibles:
        illis = (
            '<h2 class="ko">Fichiers illisibles</h2><ul>'
            + "".join(
                f"<li>{html.escape(x.nom)} : {html.escape('; '.join(x.erreurs))}</li>"
                for x in illisibles
            )
            + "</ul>"
        )
    legende = "".join(f'<span class="r-{k}"></span>{LIBELLES[k]}' for k in REPONSES)
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Suivi de la relecture</title><style>{STYLE}</style></head><body>
<h1>Suivi de la relecture</h1>
<p><small>Généré le {genere_le.strftime("%d/%m/%Y à %H:%M")}, à partir des exports seuls
(sans la clé : aucune levée d'aveugle). Entraînement exclu des indicateurs.
« Fenêtre affichée » : secondes des 40 s qui suivent le marqueur affichées au moins une
fois avant la validation, reconstituées depuis le journal.</small></p>
<table><thead><tr><th>Lecteur</th><th>Phase</th><th>Paquet</th><th>Intégrité</th>
<th>Blocs terminés</th><th>Dernière activité</th><th>Réponses</th>
<th>Temps actif médian par segment</th><th>Répartition des réponses</th>
<th>Artefacts</th><th>Fenêtre affichée</th></tr></thead><tbody>
{"".join(lignes) or '<tr><td colspan="11">Aucun export.</td></tr>'}
</tbody></table>
<p class="legende"><small>Légende :{legende}</small></p>
{illis}
</body></html>
"""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Progression des relecteurs, d'après les exports.")
    p.add_argument("exports", type=Path, nargs="+", help="dossier(s) ou fichiers d'export")
    p.add_argument("--sortie", type=Path, default=None)
    args = p.parse_args(argv)
    premier = args.exports[0]
    sortie = args.sortie or (premier if premier.is_dir() else premier.parent) / NOM_SORTIE
    if dans_le_depot(sortie.parent):
        print("Erreur : la page de suivi doit être écrite hors du dépôt.", file=sys.stderr)
        return 2
    lectures, illisibles = regrouper(charger(args.exports))
    resumes = [resume(x) for x in sorted(lectures, key=lambda x: (x.phase, x.lecteur))]
    sortie.write_text(rendre(resumes, illisibles, dt.datetime.now()), encoding="utf-8")
    code = 0
    for r in resumes:
        etat = "intègre" if r["integre"] else f"{len(r['erreurs'])} erreur(s)"
        fin = ", terminé" if r["complet"] else ""
        print(
            f"{r['lecteur']} phase {r['phase']} : {r['n_reponses']} réponse(s), "
            f"blocs terminés : {len(r['blocs_termines'])}{fin} ; {etat}"
        )
        print(
            f"  fenêtre affichée : {r['n_apres_complet']}/{r['n_reponses']} réponse(s) avec "
            f"≥ {SEUIL_COMPLET_S:.0f} s après le marqueur ; {len(r['brefs'])} validée(s) avec "
            f"moins de {SEUIL_BREF_S:.0f} s après"
        )
        for b in r["brefs"]:
            print(
                f"    bloc {b['bloc']}, rang {b['rang']} : {b['vu_apres_s']:.0f} s après, "
                f"{b['vu_avant_s']:.0f} s avant"
            )
        code |= not r["integre"]
    for x in illisibles:
        print(f"{x.nom} : illisible")
        code = 1
    print(f"Page écrite : {sortie.name}")
    return code


if __name__ == "__main__":
    sys.exit(main())
