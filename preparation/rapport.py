"""Rapport de préparation (CAHIER_DES_CHARGES.md, § 4.8), écrit dans le dossier secret.

Il contient des codes d'EEG et de patients : il ne quitte jamais le dossier
secret. Grégoire le valide avant toute distribution.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

from preparation.tirage import Tirage


def _md(df: pd.DataFrame, index: bool = False) -> str:
    """Tableau Markdown sans dépendance (pandas.to_markdown exige tabulate)."""
    if index:
        df = df.reset_index()
    cols = [
        " ".join(str(x) for x in c if str(x)) if isinstance(c, tuple) else str(c)
        for c in df.columns
    ]
    lignes = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for row in df.itertuples(index=False):
        cellules = []
        for v in row:
            if isinstance(v, float):
                cellules.append("" if np.isnan(v) else f"{v:.3g}")
            else:
                cellules.append(str(v))
        lignes.append("| " + " | ".join(cellules) + " |")
    return "\n".join(lignes)


def _strate(cle: pd.DataFrame) -> pd.Series:
    s = cle["categorie"].where(~cle["ancre_phase1"], "ancre")
    t = cle["tertile_q"].astype(int).astype(str)
    return s.where(s != "appel", "appel_T" + t)


def _figures(dossier: Path, tirage: Tirage, candidats: pd.DataFrame) -> list[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    dossier.mkdir(parents=True, exist_ok=True)
    cle = tirage.cle
    uniques = cle[(cle["doublon_de"] == "") & (cle["categorie"] != "entrainement")]
    noms = []

    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
    for ax, (phase, vrais) in zip(axes, ((1, ["appel"]), (2, ["clap", "pince"])), strict=True):
        u = uniques[uniques["phase"] == phase]
        bins = np.linspace(0, 300, 31)
        for nom, sel in (
            ("vrais", u["categorie"].isin(vrais)),
            ("fantômes", u["categorie"] == "fantome"),
        ):
            v = u.loc[sel, "voisin_s"].fillna(300).clip(upper=300)
            ax.hist(v, bins=bins, alpha=0.55, label=f"{nom} (n = {sel.sum()})", density=True)
        ax.axvline(40, color="k", ls=":", lw=1)
        ax.set_xlabel("voisin_s : distance à la stimulation voisine (s, tronquée à 300)")
        ax.set_ylabel("densité")
        ax.set_title(f"Phase {phase}")
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(dossier / "voisins.png", dpi=110)
    plt.close(fig)
    noms.append("voisins.png")

    fig, ax = plt.subplots(figsize=(7, 3.8))
    cats = ["appel", "clap", "pince", "fantome", "entrainement"]
    donnees = [
        cle.loc[(cle["categorie"] == c) & (cle["doublon_de"] == ""), "duree_stim_s"] for c in cats
    ]
    ax.boxplot([d.to_numpy() for d in donnees], tick_labels=cats)
    ax.set_ylabel("durée de stimulation (s)")
    fig.tight_layout()
    fig.savefig(dossier / "durees.png", dpi=110)
    plt.close(fig)
    noms.append("durees.png")

    fig, ax = plt.subplots(figsize=(7, 3.8))
    q_tous = candidats.loc[candidats["categorie"] == "appel", "q_IR"].dropna()
    q_ech = uniques.loc[
        (uniques["phase"] == 1) & (uniques["categorie"] == "appel"), "q_IR"
    ].dropna()
    bins = np.linspace(0, 1, 21)
    ax.hist(
        q_tous, bins=bins, alpha=0.5, density=True, label=f"appels éligibles (n = {len(q_tous)})"
    )
    ax.hist(q_ech, bins=bins, alpha=0.5, density=True, label=f"échantillon (n = {len(q_ech)})")
    ax.set_xlabel("q (feature I_R)")
    ax.set_ylabel("densité")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(dossier / "q.png", dpi=110)
    plt.close(fig)
    noms.append("q.png")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    for ax, phase in zip(axes, (1, 2), strict=True):
        e = cle[(cle["phase"] == phase) & (cle["categorie"] != "entrainement")]
        if e.empty:
            continue
        comp = pd.crosstab(e["bloc"], _strate(e))
        bas = np.zeros(len(comp))
        for col in comp.columns:
            ax.bar(comp.index, comp[col], bottom=bas, label=col)
            bas += comp[col].to_numpy()
        ax.set_xlabel("bloc")
        ax.set_ylabel("présentations")
        ax.set_title(f"Phase {phase} : composition des blocs")
        ax.legend(fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(dossier / "blocs.png", dpi=110)
    plt.close(fig)
    noms.append("blocs.png")
    return noms


def ecrire_rapport(
    chemin: Path,
    tirage: Tirage,
    tous_candidats: pd.DataFrame,
    voies_plates: dict[str, list[str]],
    quantification_large: dict[str, list[str]],
    controles: list[str],
    parametres: dict,
) -> None:
    cle = tirage.cle
    eligibles = tous_candidats[tous_candidats["eligible"]]
    etude = cle[cle["categorie"] != "entrainement"]
    uniques = etude[etude["doublon_de"] == ""]
    figures = _figures(chemin.parent / "rapport_figures", tirage, eligibles)
    p = []
    p.append("# Rapport de préparation — à valider avant toute distribution\n")
    p.append(
        f"Produit le {dt.datetime.now().isoformat(timespec='minutes')}. "
        "Document confidentiel : il reste dans le dossier secret.\n"
    )

    p.append("## 1. Contrôles automatiques (§ 4.9)\n")
    p.append(
        "Tous conformes.\n"
        if not controles
        else "\n".join(f"- **ÉCART** : {c}" for c in controles) + "\n"
    )

    p.append("## 2. Paramètres\n")
    p.append(
        _md(
            pd.DataFrame(
                {"paramètre": list(parametres), "valeur": [str(v) for v in parametres.values()]}
            )
        )
        + "\n"
    )

    p.append("## 3. Effectifs\n")
    tab = cle.assign(
        type=np.where(
            cle["categorie"] == "entrainement",
            "entraînement",
            np.where(
                cle["ancre_phase1"], "ancre", np.where(cle["doublon_de"] != "", "doublon", "unique")
            ),
        )
    )
    p.append(_md(pd.crosstab([tab["phase"], tab["categorie"]], tab["type"]), index=True) + "\n")
    p.append(
        f"Blocs : phase 1 = {tirage.n_blocs.get(1, 0)}, phase 2 = {tirage.n_blocs.get(2, 0)}.\n"
    )
    p.append("### Par EEG et par patient (segments uniques)\n")
    p.append(
        _md(
            pd.crosstab([uniques["pid"], uniques["eeg"]], [uniques["phase"], uniques["categorie"]]),
            index=True,
        )
        + "\n"
    )

    p.append("## 4. Exclusions\n")
    excl = tous_candidats[~tous_candidats["eligible"]]
    if excl.empty:
        p.append("Aucune.\n")
    else:
        p.append(_md(pd.crosstab(excl["motif_exclusion"], excl["categorie"]), index=True) + "\n")

    p.append("## 5. Stimulations et annotations voisines\n")
    p.append(
        "`voisin_affiche` et `annotation_affichee` sont calculées sur "
        "[début − 40 s ; fin + 40 s] ; elles seront recalculées à l'analyse sur la "
        "fenêtre affichée.\n"
    )
    lignes = []
    for phase, vrais in ((1, ["appel"]), (2, ["clap", "pince"])):
        u = uniques[uniques["phase"] == phase]
        for nom, sel in (
            ("vrais", u["categorie"].isin(vrais)),
            ("fantômes", u["categorie"] == "fantome"),
        ):
            v = u.loc[sel]
            lignes.append(
                {
                    "phase": phase,
                    "groupe": nom,
                    "n": len(v),
                    "voisin_affiche (%)": 100 * v["voisin_affiche"].mean() if len(v) else np.nan,
                    "annotation_affichee (%)": (
                        100 * v["annotation_affichee"].mean() if len(v) else np.nan
                    ),
                    "voisin_s médiane (s)": v["voisin_s"].median(),
                    "voisin_s Q1 (s)": v["voisin_s"].quantile(0.25),
                    "voisin_s Q3 (s)": v["voisin_s"].quantile(0.75),
                }
            )
    p.append(_md(pd.DataFrame(lignes)) + "\n")
    p.append("![voisins](rapport_figures/voisins.png)\n")

    p.append("## 6. Durées de stimulation\n")
    d = cle[cle["doublon_de"] == ""].groupby("categorie")["duree_stim_s"].describe()
    p.append(_md(d[["count", "min", "50%", "max"]], index=True) + "\n")
    p.append("![durées](rapport_figures/durees.png)\n")

    p.append("## 7. Composition des blocs\n")
    for phase in (1, 2):
        e = etude[etude["phase"] == phase]
        if e.empty:
            continue
        comp = pd.crosstab(e["bloc"], _strate(e))
        comp["doublons (2de présentation)"] = (e["doublon_de"] != "").groupby(e["bloc"]).sum()
        comp["total"] = e.groupby("bloc").size()
        p.append(f"### Phase {phase}\n")
        p.append(_md(comp, index=True) + "\n")
    p.append("![blocs](rapport_figures/blocs.png)\n")

    p.append("## 8. Doublons : écart entre les deux présentations\n")
    par_id = cle.set_index("presentation_id")
    lignes = []
    for row in etude[(etude["doublon_de"] != "") & ~etude["ancre_phase1"]].itertuples():
        src = par_id.loc[row.doublon_de]
        lignes.append(
            {
                "phase": row.phase,
                "écart (blocs)": row.bloc - src["bloc"],
                "écart L1 (rangs)": row.rang_L1 - src["rang_L1"],
                "écart L2 (rangs)": row.rang_L2 - src["rang_L2"],
            }
        )
    if lignes:
        ecarts = pd.DataFrame(lignes).groupby("phase").agg(["count", "min", "median", "max"])
        p.append(_md(ecarts, index=True) + "\n")
    else:
        p.append("Aucun doublon.\n")
    ancres = etude[etude["ancre_phase1"]]
    p.append(
        f"Ancres (phase 2, segments de phase 1) : {len(ancres)}, dans les blocs "
        + (", ".join(str(b) for b in sorted(ancres["bloc"])) or "–")
        + ".\n"
    )

    p.append("## 9. Distribution de q (I_R)\n")
    q_tous = eligibles.loc[eligibles["categorie"] == "appel", "q_IR"]
    q_ech = uniques.loc[(uniques["phase"] == 1) & (uniques["categorie"] == "appel"), "q_IR"]
    p.append(
        _md(
            pd.DataFrame({"appels éligibles": q_tous.describe(), "échantillon": q_ech.describe()}),
            index=True,
        )
        + "\n"
    )
    p.append("![q](rapport_figures/q.png)\n")

    p.append("## 10. Voies plates et quantification\n")
    if voies_plates:
        p.append(
            _md(
                pd.DataFrame(
                    {
                        "segment_id": list(voies_plates),
                        "voies plates": [", ".join(v) for v in voies_plates.values()],
                    }
                )
            )
            + "\n"
        )
    else:
        p.append("Aucune voie plate.\n")
    if quantification_large:
        p.append("Résolution moins fine que 0,1 µV (amplitude trop grande) :\n")
        p.append(
            _md(
                pd.DataFrame(
                    {
                        "segment_id": list(quantification_large),
                        "voies": [", ".join(v) for v in quantification_large.values()],
                    }
                )
            )
            + "\n"
        )
    else:
        p.append("Résolution de 0,1 µV partout.\n")

    p.append("## 11. Journal du tirage\n")
    p.append(
        "\n".join(f"- {ligne}" for ligne in tirage.journal) + "\n"
        if tirage.journal
        else "Rien à signaler.\n"
    )
    p.append("\nFigures : " + ", ".join(figures) + "\n")
    chemin.write_text("\n".join(p), encoding="utf-8")
