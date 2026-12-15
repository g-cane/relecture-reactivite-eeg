#!/usr/bin/env python3
"""Préparation des segments à relire (CAHIER_DES_CHARGES.md, § 4).

Lancé par Grégoire, sur son PC, jamais dans le dépôt :

    python preparation/preparer_segments.py --verifier   # contrôle des entrées
    python preparation/preparer_segments.py              # tirage et extraction

``--verifier`` n'affiche que des noms de colonnes, des effectifs, des noms de
voies et des fréquences d'échantillonnage. Aucune ligne de données, aucun
champ d'en-tête EDF, aucune annotation, aucun nom de fichier.

Le tirage des deux phases est fait une seule fois, à la première exécution
(les plans sont figés avant toute lecture) ; une nouvelle exécution est
refusée sans ``--forcer``. La graine (128 bits) est créée à la première
exécution dans le dossier secret.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import platform
import random
import secrets
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):  # lancement direct : python preparation/preparer_segments.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd
import yaml

from outils.verifier_absence_donnees import masquer
from preparation import entrees as E
from preparation.config import RACINE_DEPOT, Config, ErreurConfig, dans_le_depot, lire_config
from preparation.extraction import (
    SegmentExtrait,
    ecrire_cache,
    extraire_tous,
    longueur_commune,
    quantifier,
)
from preparation.rapport import ecrire_rapport
from preparation.tirage import ErreurTirage, Tirage, controler, tirer

VERSION_CODE = "0.2.0"
BITS_GRAINE = 128


# --------------------------------------------------------------------------
# Mode --verifier


def _sortie(lignes: list[str]) -> None:
    for ligne in lignes:
        print(masquer(ligne))


def verifier(chemin_config: Path) -> int:
    """Affiche seulement des métadonnées sûres ; s'arrête si une colonne manque."""
    lignes = ["Vérification des entrées (aucune ligne de données n'est affichée)", ""]
    try:
        brut = yaml.safe_load(chemin_config.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        print("config_local.yaml introuvable.", file=sys.stderr)
        return 2
    racine = Path(str(brut.get("racine_pipeline") or ""))
    dossier_edf = Path(str(brut.get("dossier_edf") or ""))
    for nom, chemin in (("racine_pipeline", racine), ("dossier_edf", dossier_edf)):
        if not chemin.is_dir():
            print(f"{nom} : dossier introuvable.", file=sys.stderr)
            return 2
        if dans_le_depot(chemin):
            print(f"{nom} : ce chemin est dans le dépôt git : refus.", file=sys.stderr)
            return 2
    dossier_epochs = None
    if brut.get("dossier_epochs") is not None:
        dossier_epochs = Path(str(brut["dossier_epochs"]))
        if not dossier_epochs.is_dir() or dans_le_depot(dossier_epochs):
            print("dossier_epochs : dossier introuvable ou dans le dépôt.", file=sys.stderr)
            return 2

    manque = False
    lignes.append("1. Fichiers et colonnes")
    for nom, parties in E.FICHIERS.items():
        relatif = "/".join(parties)
        chemin = E.chemin_table(racine, nom, dossier_epochs)
        if dossier_epochs is not None and chemin.parent == dossier_epochs:
            relatif = f"(dossier_epochs)/{parties[-1]}"
        if not chemin.is_file():
            lignes.append(f"  {relatif} : FICHIER MANQUANT")
            ailleurs = E.chercher_ailleurs(racine, nom)
            if ailleurs:
                lignes.append(
                    "    trouvé ailleurs sous racine_pipeline : " + ", ".join(ailleurs[:5])
                )
            manque = True
            continue
        df = E.lire_table(racine, nom, dossier_epochs)
        lignes.append(f"  {relatif} : {len(df)} lignes")
        lignes.append(f"    colonnes : {', '.join(map(str, df.columns))}")
        manquantes = E.colonnes_manquantes(nom, list(map(str, df.columns)))
        if manquantes:
            lignes.append(f"    COLONNES ATTENDUES MANQUANTES : {', '.join(manquantes)}")
            manque = True
    if manque:
        lignes.append("")
        lignes.append("Arrêt : des fichiers ou des colonnes attendus manquent.")
        _sortie(lignes)
        return 1

    tables = E.lire_tables(racine, dossier_epochs)
    lignes += ["", "2. Effectifs et appariement"]
    inclus = tables.eeg_inclus
    lignes.append(
        f"  EEG inclus : {inclus['eeg'].nunique()} ; patients : {inclus['pid'].nunique()}"
    )
    r = tables.rangs
    stims = r.drop_duplicates(["eeg", "onset_ms"])
    for t in E.TYPES_STIM:
        lignes.append(f"  stimulations des rangs « {t} » : {int((stims['type'] == t).sum())}")
    autres = sorted(set(stims["type"]) - set(E.TYPES_STIM))
    if autres:
        lignes.append(f"  AUTRES TYPES dans les rangs : {len(autres)} valeur(s) inattendue(s)")
    lignes.append(
        f"  features par stimulation : {r.groupby(['eeg', 'onset_ms'])['feature'].nunique().max()}"
        f" ; feature I_R présente : {'oui' if (r['feature'] == 'I_R').any() else 'NON'}"
    )
    n_ir = r[r["feature"] == "I_R"].drop_duplicates(["eeg", "onset_ms"]).shape[0]
    lignes.append(f"  stimulations avec q de I_R : {n_ir} / {len(stims)}")
    ep = tables.episodes
    vrais = ep[ep["evenement"] != "faux"]
    lignes.append(
        "  épisodes réels : "
        + ", ".join(f"{t} {int((vrais['type'] == t).sum())}" for t in E.TYPES_STIM)
        + f" ; fantômes : {int((ep['evenement'] == 'faux').sum())}"
    )
    autres = sorted(set(vrais["type"]) - set(E.TYPES_STIM))
    if autres:
        lignes.append(f"  AUTRES TYPES dans les épisodes : {len(autres)} valeur(s) inattendue(s)")
    meta = tables.meta
    par_source = meta.groupby("source")["episode_ok"].agg(["size", "sum"])
    lignes.append(
        "  métadonnées (lignes ; dont episode_ok vrai) : "
        + ", ".join(
            f"{k} {int(par_source.loc[k, 'size'])} ; {int(par_source.loc[k, 'sum'])}"
            for k in (*E.TYPES_STIM, "faux")
            if k in par_source.index
        )
    )
    fs = meta["fs_orig"].value_counts().sort_index()
    lignes.append("  fs_orig : " + ", ".join(f"{f:g} Hz ({n} époques)" for f, n in fs.items()))
    lignes.append("  contrôles d'appariement (0 attendu partout) :")
    for libelle, n in E.controles_appariement(tables).items():
        lignes.append(f"    {libelle} : {n}{'' if n == 0 else '  <-- À VÉRIFIER'}")
    non_inclus = ep[(ep["evenement"] != "faux") & ~ep["eeg"].isin(set(inclus["eeg"]))]
    lignes.append(f"  épisodes réels d'EEG non inclus (sans rangs, normal) : {len(non_inclus)}")
    lignes.append("  durées des épisodes analysés, par fichier de métadonnées :")
    for k, d in E.diagnostic_durees(tables).items():
        lignes.append(f"    {k} : " + " ; ".join(f"{a} {n}" for a, n in d.items()))
    inv = tables.inventaire
    classes = inv["classe"].value_counts()
    if len(classes) <= 15:
        lignes.append(
            "  inventaire, par type (dont ignorées) : "
            + ", ".join(
                f"{k} {v} ({int(inv.loc[inv['classe'] == k, 'ignoree'].sum())})"
                for k, v in classes.items()
            )
        )
    else:
        lignes.append(f"  inventaire : {len(classes)} types distincts (trop pour être listés)")
    voisines = inv["classe"].isin(E.CLASSES_STIMULATION) & ~inv["ignoree"]
    lignes.append(f"  annotations comptées comme stimulations voisines : {int(voisines.sum())}")

    lignes += ["", "3. EDF"]
    index = E.indexer_edf(dossier_edf)
    lignes.append(f"  fichiers EDF trouvés : {len(index)}")
    eegs = sorted(set(inclus["eeg"]))
    trouves = [e for e in eegs if e in index]
    lignes.append(f"  EEG inclus avec un EDF : {len(trouves)} / {len(eegs)}")
    infos, n_illisibles = {}, 0
    for e in trouves:
        try:
            infos[e] = E.lire_info_edf(index[e])
        except Exception:  # noqa: BLE001 - compté, jamais nommé
            n_illisibles += 1
    lignes.append(
        f"  EDF illisibles : {n_illisibles}{'' if n_illisibles == 0 else '  <-- À VÉRIFIER'}"
    )
    frequences = pd.Series([i.fs for i in infos.values()]).value_counts().sort_index()
    lignes.append(
        "  fréquences d'échantillonnage : "
        + ", ".join(f"{f:g} Hz ({n} EDF)" for f, n in frequences.items())
    )
    fs_edf = {e: i.fs for e, i in infos.items()}
    m = meta[meta["eeg"].isin(fs_edf)]
    n_diff = int((m["fs_orig"] != m["eeg"].map(fs_edf)).sum())
    lignes.append(f"  époques dont fs_orig diffère de la fréquence de l'EDF : {n_diff}")
    lignes.append(
        f"  EDF avec les 8 électrodes : {sum(not i.manquantes for i in infos.values())}"
        f" ; avec une voie ECG : {sum(i.ecg is not None for i in infos.values())}"
    )
    if infos:
        info = infos[random.SystemRandom().choice(sorted(infos))]
        lignes.append("  EDF pris au hasard :")
        lignes.append(f"    fréquence : {info.fs:g} Hz")
        lignes.append(f"    voies : {', '.join(info.libelles)}")
        corresp = ", ".join(
            f"{E.NOM_AFFICHE.get(v, v)} ← {info.voies.get(v, 'ABSENTE')}" for v in E.VOIES_EDF
        )
        lignes.append(f"    correspondance : {corresp}")
        lignes.append(f"    ECG : {info.ecg or 'aucune'}")

    lignes += ["", "4. Éligibilité (fenêtre ± 45 s, 8 électrodes)"]
    cands = E.construire_candidats(tables, dossier_edf, lire_edf=lambda p: infos[E.cle_eeg(p.name)])
    t = cands.table
    for cat in ("appel", "clap", "pince", "fantome"):
        sous = t[t["categorie"] == cat]
        el = sous[sous["eligible"]]
        motifs = sous.loc[~sous["eligible"], "motif_exclusion"].value_counts()
        detail = ", ".join(f"{m} {n}" for m, n in motifs.items()) or "aucune exclusion"
        part = f"{100 * el['voisin_affiche'].mean():.1f} %" if len(el) else "–"
        lignes.append(
            f"  {cat} : {len(el)} éligibles / {len(sous)} ({detail}) ; voisin_affiche : {part}"
        )
    lignes += ["", "5. Faisabilité de l'appariement des fantômes sur voisin_affiche (indicatif)"]
    lignes += _faisabilite_fantomes(cands.eligibles, brut)
    _sortie(lignes)
    return 0


def _nombre(d: dict, cle: str):
    v = (d or {}).get(cle)
    return v if isinstance(v, int | float) and not isinstance(v, bool) else None


def _max_sans_recouvrement(fantomes: pd.DataFrame) -> int:
    """Nombre maximal de fantômes dont les fenêtres affichées sont deux à deux
    disjointes (ordonnancement d'intervalles, glouton exact, EEG par EEG)."""
    total = 0
    for _, g in fantomes.groupby("eeg"):
        fin_derniere = -np.inf
        fenetres = zip(g["onset_s"] - 40.0, g["fin_s"] + 40.0, strict=True)
        for debut, fin in sorted(fenetres, key=lambda x: x[1]):
            if debut >= fin_derniere:
                total += 1
                fin_derniere = fin
    return total


def _verdict(cible: int, minimum: int, dispo: int) -> str:
    if cible <= dispo:
        return "possible"
    return "limite (échec probable)" if minimum <= dispo else "IMPOSSIBLE"


def _pire(verdicts: list[str]) -> str:
    for v in ("IMPOSSIBLE", "limite (échec probable)"):
        if v in verdicts:
            return v
    return "possible"


def _faisabilite_fantomes(el: pd.DataFrame, brut: dict) -> list[str]:
    """Faisabilité de l'appariement des fantômes sur voisin_affiche (indicatif).

    Un fantôme dont la fenêtre affichée recouvre celle d'une stimulation retenue
    est exclu : un fantôme « voisin » n'est utilisable que s'il est voisin d'une
    annotation non retenue. Les fantômes voisins sont partagés entre les deux
    phases. Bornes optimistes (recouvrements entre fantômes et quotas par EEG
    non comptés)."""
    import math

    from preparation.config import charger_lecture
    from preparation.tirage import Fenetres

    tol = float(charger_lecture()["tolerance_voisin_affiche_points"]) / 100.0
    fantomes = el[el["categorie"] == "fantome"]
    p1, p2 = brut.get("phase1") or {}, brut.get("phase2") or {}
    par = "eeg" if p2.get("n_par_patient") == "eeg" else "pid"  # unité du tirage en phase 2
    types = [t for t in (p2.get("types") or ["clap", "pince"]) if t in ("clap", "pince")]
    out, besoins = [], []
    for phase, retenues, reference, ratio in (
        (1, ["appel"], ["appel"], _nombre(p1, "ratio_fantomes")),
        (2, ["appel", *types], types, _nombre(p2, "ratio_fantomes")),
    ):
        ref = el[el["categorie"].isin(reference)]
        occ = Fenetres()
        for row in el[el["categorie"].isin(retenues)].itertuples():
            occ.ajouter_ligne(row)
        compat = fantomes[[not occ.recouvre_ligne(r) for r in fantomes.itertuples()]]
        voisins = compat["voisin_affiche"].astype(bool)
        k_v = _max_sans_recouvrement(compat[voisins])
        k_n = _max_sans_recouvrement(compat[~voisins])
        p = float(ref["voisin_affiche"].mean()) if len(ref) else 0.0
        ligne = (
            f"  phase {phase} : fantômes utilisables {len(compat)} ; sans recouvrement "
            f"mutuel : voisins {k_v}, non voisins {k_n}"
        )
        if ratio is not None:
            if phase == 1:
                n_present = len(ref)
            else:  # un clap et une pince par patient (ou par EEG)
                n_present = sum(ref.loc[ref["categorie"] == t, par].nunique() for t in types)
            n_f = int(ratio * n_present + 0.5)
            besoin = []
            for part in (p, 1 - p):
                cible = int(part * n_f + 0.5)
                besoin.append((cible, max(0, math.ceil((part - tol) * n_f - 1e-9))))
            besoins.append((besoin, (k_v, k_n)))
            verdicts = [_verdict(c, m, k) for (c, m), k in zip(besoin, (k_v, k_n), strict=True)]
            ligne += (
                f" ; ≈ {n_f} fantômes, dont voisins visés {besoin[0][0]} "
                f"(min. {besoin[0][1]}) et non voisins visés {besoin[1][0]} "
                f"(min. {besoin[1][1]}) : " + _pire(verdicts)
            )
        out.append(ligne)
    if len(besoins) == 2:
        verdicts = []
        for s in (0, 1):
            cible = besoins[0][0][s][0] + besoins[1][0][s][0]
            minimum = besoins[0][0][s][1] + besoins[1][0][s][1]
            verdicts.append(_verdict(cible, minimum, besoins[0][1][s]))
        out.append("  deux phases ensemble : " + _pire(verdicts))
    out.append("  (indicatif : borne optimiste, les quotas par EEG ne sont pas comptés)")
    return out


# --------------------------------------------------------------------------
# Graine et empreintes


def sha256_fichier(chemin: Path) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def lire_ou_creer_graine(dossier_secret: Path) -> tuple[int, bytes]:
    """Graine de 128 bits et sel d'engagement de 32 octets (accord du 13/12/2026, Q4)."""
    f_graine = dossier_secret / "graine.txt"
    f_sel = dossier_secret / "sel_engagement.txt"
    if not f_graine.exists():
        f_graine.write_text(f"{secrets.randbits(BITS_GRAINE):032x}\n", encoding="ascii")
    if not f_sel.exists():
        f_sel.write_text(secrets.token_hex(32) + "\n", encoding="ascii")
    graine = int(f_graine.read_text(encoding="ascii").strip(), 16)
    sel = bytes.fromhex(f_sel.read_text(encoding="ascii").strip())
    return graine, sel


def engagement_graine(graine: int, sel: bytes) -> str:
    return hashlib.sha256(graine.to_bytes(BITS_GRAINE // 8, "big") + sel).hexdigest()


def _commit_git() -> str | None:
    try:
        r = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=RACINE_DEPOT, capture_output=True, text=True
        )
        h = r.stdout.strip()
        return h if r.returncode == 0 and len(h) == 40 else None
    except OSError:
        return None


def ecrire_engagement(dossier: Path, phase: int, empreintes: dict[str, str]) -> Path:
    contenu = {
        "phase": phase,
        "algorithme": "sha256",
        "date": dt.datetime.now(dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "version_code": VERSION_CODE,
        "sha256": empreintes,
    }
    commit = _commit_git()
    if commit:
        contenu["commit"] = commit
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"phase{phase}.json"
    chemin.write_text(json.dumps(contenu, indent=2) + "\n", encoding="utf-8")
    return chemin


# --------------------------------------------------------------------------
# Préparation complète


SORTIES = ("cle_segments.csv", "rapport_preparation.md", "journal_preparation.txt")


def preparer(config: Config, dossier_engagements: Path, forcer: bool = False) -> dict:
    secret = config.dossier_secret
    secret.mkdir(parents=True, exist_ok=True)
    if (secret / "cle_segments.csv").exists() and not forcer:
        raise ErreurTirage(
            "un tirage existe déjà dans le dossier secret : refus (utilisez --forcer "
            "seulement si aucun paquet n'a été distribué)."
        )
    graine, sel = lire_ou_creer_graine(secret)
    tables = E.lire_tables(config.racine_pipeline, config.dossier_epochs)
    cands = E.construire_candidats(tables, config.dossier_edf)
    eligibles = cands.eligibles
    tirage = tirer(eligibles, config, graine)
    ecarts = controler(tirage, config, eligibles)

    # Extraction : un passage par segment unique, puis cache par phase.
    cle = tirage.cle
    segments = cle.drop_duplicates("segment_id")[["segment_id", "eeg", "onset_s", "fin_s"]]
    lecture = config.lecture
    extraits = extraire_tous(
        segments,
        cands.infos_edf,
        float(lecture["fs_cible_Hz"]),
        float(lecture["fenetre_affichee_s"][1]) + float(lecture["marge_filtre_s"]),
    )
    n_total = longueur_commune(
        [s.duree_stim_s for s in extraits.values()],
        float(lecture["fs_cible_Hz"]),
        float(lecture["fenetre_affichee_s"][1]) + float(lecture["marge_filtre_s"]),
    )
    plates = {k: s.voies_plates for k, s in extraits.items() if s.voies_plates}
    larges = _quantification_large(extraits, float(lecture["quantification"]["resolution_max_uV"]))
    if any(s.n_utile > n_total for s in extraits.values()):
        ecarts.append("un segment dépasse la longueur commune")

    empreintes: dict[str, str] = {}
    cle.to_csv(secret / "cle_segments.csv", index=False)
    empreintes["cle_segments.csv"] = sha256_fichier(secret / "cle_segments.csv")
    for (lecteur, phase), plan in tirage.plans.items():
        nom = f"plan_{lecteur}_phase{phase}.csv"
        plan.to_csv(secret / nom, index=False)
        empreintes[nom] = sha256_fichier(secret / nom)
    for phase in (1, 2):
        pres = cle[cle["phase"] == phase][["store_id", "presentation_id", "segment_id"]]
        if pres.empty:
            continue
        sous = {k: extraits[k] for k in pres["segment_id"].unique()}
        nom = f"cache_signaux_phase{phase}.h5"
        ecrire_cache(secret / nom, sous, pres, n_total)
        empreintes[nom] = sha256_fichier(secret / nom)

    parametres = {
        "phase1.ratio_fantomes": config.phase1.ratio_fantomes,
        "phase1.part_doublons": config.phase1.part_doublons,
        "phase2.n_par_patient": config.phase2.n_par_patient,
        "phase2.types": ", ".join(config.phase2.types),
        "phase2.ratio_fantomes": config.phase2.ratio_fantomes,
        "phase2.part_doublons": config.phase2.part_doublons,
        "phase2.part_ancres_phase1": config.phase2.part_ancres_phase1,
        "taille_bloc": config.taille_bloc,
        "n_entrainement": config.n_entrainement,
        "longueur_commune (échantillons)": n_total,
    }
    ecrire_rapport(
        secret / "rapport_preparation.md", tirage, cands.table, plates, larges, ecarts, parametres
    )
    empreintes["rapport_preparation.md"] = sha256_fichier(secret / "rapport_preparation.md")
    _ecrire_journal(secret / "journal_preparation.txt", parametres, empreintes, tirage, ecarts)

    # Engagements : empreintes seulement (paquets ajoutés au jalon J3).
    engagements = []
    if not ecarts:
        g = engagement_graine(graine, sel)
        for phase in (1, 2):
            emp = {"cle_segments": empreintes["cle_segments.csv"], "graine_salee": g}
            for lecteur in ("L1", "L2"):
                cle_plan = f"plan_{lecteur}_phase{phase}.csv"
                if cle_plan in empreintes:
                    emp[f"plan_{lecteur.lower()}"] = empreintes[cle_plan]
            engagements.append(ecrire_engagement(dossier_engagements, phase, emp))
    return {
        "tirage": tirage,
        "ecarts": ecarts,
        "n_total": n_total,
        "engagements": engagements,
        "extraits": extraits,
        "candidats": cands,
    }


def _quantification_large(extraits: dict[str, SegmentExtrait], resolution: float) -> dict:
    sortie = {}
    for k, s in extraits.items():
        _, echelles = quantifier(s.donnees, resolution)
        larges = [v for v, e in zip(s.voies, echelles, strict=True) if e > resolution + 1e-12]
        if larges:
            sortie[k] = larges
    return sortie


def _ecrire_journal(
    chemin: Path, parametres: dict, empreintes: dict, tirage: Tirage, ecarts: list[str]
) -> None:
    import h5py
    import mne
    import scipy

    lignes = [
        f"date : {dt.datetime.now().isoformat(timespec='seconds')}",
        f"version du code : {VERSION_CODE} ; commit : {_commit_git() or 'inconnu'}",
        f"python {platform.python_version()} ; numpy {np.__version__} ; scipy {scipy.__version__}"
        f" ; pandas {pd.__version__} ; mne {mne.__version__} ; h5py {h5py.__version__}",
        "",
        "paramètres :",
        *[f"  {k} = {v}" for k, v in parametres.items()],
        "",
        "statistiques du tirage :",
        *[f"  {k} : {v}" for k, v in tirage.stats.items()],
        "",
        "journal du tirage :",
        *[f"  {ligne}" for ligne in tirage.journal],
        "",
        "contrôles (§ 4.9) : " + ("conformes" if not ecarts else "ÉCARTS"),
        *[f"  {e}" for e in ecarts],
        "",
        "SHA-256 des sorties :",
        *[f"  {v}  {k}" for k, v in sorted(empreintes.items())],
    ]
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")


def _erreur_inattendue(e: BaseException) -> str:
    import traceback

    racine = str(RACINE_DEPOT)
    lieux = [
        f"{Path(f.filename).relative_to(racine).as_posix()}:{f.lineno} ({f.name})"
        for f in traceback.extract_tb(e.__traceback__)
        if f.filename.startswith(racine)
    ]
    message = masquer(str(e)).replace("\\", "/")
    message = " ".join(
        m for m in message.split() if "/" not in m and not m.lower().endswith(".edf")
    )
    return (
        f"Erreur inattendue ({type(e).__name__}) : {message}\n"
        f"  dans : {' <- '.join(reversed(lieux)) or 'bibliothèque externe'}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Préparation des segments à relire.")
    parser.add_argument("--config", type=Path, default=Path("config_local.yaml"))
    parser.add_argument("--verifier", action="store_true", help="contrôle des entrées seulement")
    parser.add_argument("--forcer", action="store_true", help="refaire un tirage existant")
    parser.add_argument(
        "--dossier-engagements",
        type=Path,
        default=RACINE_DEPOT / "engagements",
        help="où écrire engagements/phaseX.json (par défaut : le dépôt)",
    )
    args = parser.parse_args(argv)
    try:
        if args.verifier:
            return verifier(args.config)
        config = lire_config(args.config)
        r = preparer(config, args.dossier_engagements, forcer=args.forcer)
    except (ErreurConfig, E.ErreurEntrees, ErreurTirage) as e:
        print(f"Erreur : {masquer(str(e))}", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001
        # Pas de trace complète : un message de bibliothèque peut citer un chemin
        # ou un nom de fichier. On donne le type, le message masqué et l'endroit
        # du code du dépôt où l'erreur est survenue.
        print(_erreur_inattendue(e), file=sys.stderr)
        return 3
    cle = r["tirage"].cle
    print("Préparation terminée.")
    for phase in (1, 2):
        sous = cle[cle["phase"] == phase]
        n_blocs = r["tirage"].n_blocs.get(phase, 0)
        print(f"  phase {phase} : {len(sous)} présentations, {n_blocs} blocs")
    if r["ecarts"]:
        print(
            "CONTRÔLES NON CONFORMES : voir rapport_preparation.md. Rien n'est engagé.",
            file=sys.stderr,
        )
        return 1
    print("Contrôles conformes. Lisez et validez rapport_preparation.md (dossier secret),")
    print("puis committez engagements/ avant toute distribution.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
