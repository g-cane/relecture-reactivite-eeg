"""Lecture des sorties du pipeline et des EDF ; éligibilité des événements.

CAHIER_DES_CHARGES.md, § 3 et § 4.1. Ce module ne fait aucun tirage.

Toutes les tables sont lues localement, sur le PC de préparation. Rien de ce
qui est lu ici n'est affiché, sauf par ``resume_verification`` (effectifs,
noms de colonnes, noms de voies et fréquence d'échantillonnage seulement).
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

TYPES_STIM = ("appel", "clap", "pince")
CLASSES_STIMULATION = ("appel", "clap", "pince", "mixte")

# Voies EDF attendues (noms 10-20 modernes) et leur nom affiché.
VOIES_EDF = ("Fp1", "Fp2", "T7", "C3", "C4", "T8", "O1", "O2")
NOM_AFFICHE = {"T7": "T3", "T8": "T4"}
VOIES_CANONIQUES = tuple(NOM_AFFICHE.get(v, v) for v in VOIES_EDF)
SYNONYMES = {"T3": "T7", "T4": "T8"}

MARGE_FILTRE_S = 5.0
FENETRE_AFFICHEE_S = 40.0
MARGE_TOTALE_S = FENETRE_AFFICHEE_S + MARGE_FILTRE_S  # 45 s de chaque côté

FICHIERS = {
    "rangs": ("riemann", "reactivite_P_rangs_appels_toutes.csv"),
    "episodes": ("riemann", "reactivite_P_episodes_toutes.csv"),
    "inventaire": ("riemann", "inventaire_annotations.csv"),
    "eeg_inclus": ("riemann", "reactivite_P_eeg_toutes.csv"),
    **{f"epochs_{k}": ("epochs", f"{k}_10s_post_metadata.xlsx") for k in (*TYPES_STIM, "faux")},
}

# Colonnes attendues (§ 3). Pour l'inventaire, dont le cahier des charges ne
# fixe pas les noms, on accepte plusieurs candidats par rôle.
COLONNES = {
    "rangs": ("eeg", "pid", "appel", "onset_s", "feature", "q", "type"),
    "episodes": (
        "evenement", "eeg", "pid", "episode", "onset_s", "type", "dt_prec_stim_s",
        "type_prec_stim",
    ),
    "eeg_inclus": ("eeg", "pid"),
    **{f"epochs_{k}": ("file", "onset_s", "duree_annot_s") for k in (*TYPES_STIM, "faux")},
}  # fmt: skip
CANDIDATS_INVENTAIRE = {
    "eeg": ("eeg", "file", "fichier"),
    "onset_s": ("onset_s", "onset", "instant_s", "t_s"),
    "classe": ("classe", "class", "categorie", "type"),
    "duree_s": ("duree_s", "duration_s", "duration", "duree", "duree_annot_s"),  # facultative
}
CANDIDATS_VALIDITE = ("fenetre_valide", "valide", "valid", "fenetre_ok", "ok")


class ErreurEntrees(ValueError):
    """Entrées non conformes : colonne manquante, incohérence, ambiguïté."""


# --------------------------------------------------------------------------
# Normalisations


def cle_eeg(valeur: object) -> str:
    """Identifiant d'EEG : nom de base sans extension .edf ni chemin."""
    s = str(valeur).strip().replace("\\", "/").rsplit("/", 1)[-1]
    return s[:-4] if s.lower().endswith(".edf") else s


def onset_ms(x: float) -> int:
    """Instant arrondi au millième (clé d'appariement, § 3)."""
    return int(math.floor(float(x) * 1000.0 + 0.5))


def _sans_accents(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn"
    ).lower()


def normaliser_classe(valeur: object) -> str:
    s = _sans_accents(str(valeur)).strip()
    return {"ignoree": "ignoree", "ignore": "ignoree"}.get(s, s)


_PREFIXES_VOIE = re.compile(r"^(?:EEG|POL|EKG|ECG)\s+", re.IGNORECASE)


def nom_electrode(libelle: str) -> str | None:
    """Nom d'électrode EEG d'un libellé EDF (« EEG Fp1-REF » → « Fp1 »), ou None.

    Les anciens noms T3 et T4 sont ramenés à T7 et T8.
    """
    s = _PREFIXES_VOIE.sub("", libelle.strip())
    s = re.split(r"[-–/ ]", s, maxsplit=1)[0].strip()
    for v in VOIES_EDF:
        if s.upper() == v.upper():
            return v
    for ancien, moderne in SYNONYMES.items():
        if s.upper() == ancien:
            return moderne
    return None


def est_ecg(libelle: str) -> bool:
    u = libelle.upper()
    return "ECG" in u or "EKG" in u


@dataclass
class InfoEDF:
    chemin: Path
    fs: float
    duree_s: float
    libelles: list[str]
    voies: dict[str, str]  # voie EDF canonique (T7…) → libellé
    ecg: str | None
    manquantes: list[str]
    remarques: list[str] = field(default_factory=list)


def correspondance_voies(
    libelles: list[str],
) -> tuple[dict[str, str], str | None, list[str], list[str]]:
    voies: dict[str, str] = {}
    remarques: list[str] = []
    for lib in libelles:
        v = nom_electrode(lib)
        if v is None:
            continue
        if v in voies:
            raise ErreurEntrees(f"voie {v} présente deux fois dans un EDF")
        voies[v] = lib
    ecgs = [lib for lib in libelles if est_ecg(lib)]
    if len(ecgs) > 1:
        remarques.append(f"{len(ecgs)} voies ECG : la première est retenue")
    manquantes = [v for v in VOIES_EDF if v not in voies]
    return voies, (ecgs[0] if ecgs else None), manquantes, remarques


def lire_info_edf(chemin: Path) -> InfoEDF:
    import mne

    raw = mne.io.read_raw_edf(chemin, preload=False, verbose="ERROR")
    libelles = list(raw.ch_names)
    voies, ecg, manquantes, remarques = correspondance_voies(libelles)
    return InfoEDF(
        chemin=chemin,
        fs=float(raw.info["sfreq"]),
        duree_s=raw.n_times / float(raw.info["sfreq"]),
        libelles=libelles,
        voies=voies,
        ecg=ecg,
        manquantes=manquantes,
        remarques=remarques,
    )


def indexer_edf(dossier: Path) -> dict[str, Path]:
    index: dict[str, Path] = {}
    for p in sorted(dossier.rglob("*")):
        if p.is_file() and p.suffix.lower() == ".edf":
            cle = cle_eeg(p.name)
            if cle in index:
                raise ErreurEntrees("deux EDF portent le même nom dans le dossier des EDF")
            index[cle] = p
    return index


# --------------------------------------------------------------------------
# Lecture des tables


def chemin_table(racine: Path, nom: str, dossier_epochs: Path | None = None) -> Path:
    """Chemin d'une table ; les fichiers « epochs » peuvent être ailleurs (dossier_epochs)."""
    if dossier_epochs is not None and FICHIERS[nom][0] == "epochs":
        return Path(dossier_epochs) / FICHIERS[nom][-1]
    return racine.joinpath(*FICHIERS[nom])


def chercher_ailleurs(racine: Path, nom: str) -> list[str]:
    """Emplacements (relatifs à la racine) d'un fichier attendu mais absent de sa place."""
    fichier = FICHIERS[nom][-1].lower()
    return sorted(
        p.relative_to(racine).as_posix()
        for p in racine.rglob("*")
        if p.is_file() and p.name.lower() == fichier
    )


def lire_table(racine: Path, nom: str, dossier_epochs: Path | None = None) -> pd.DataFrame:
    chemin = chemin_table(racine, nom, dossier_epochs)
    if not chemin.is_file():
        raise ErreurEntrees(f"fichier manquant : {'/'.join(FICHIERS[nom])}")
    return pd.read_csv(chemin) if chemin.suffix == ".csv" else pd.read_excel(chemin)


def colonnes_manquantes(nom: str, colonnes: list[str]) -> list[str]:
    if nom == "inventaire":
        return [
            role
            for role, candidats in CANDIDATS_INVENTAIRE.items()
            if role != "duree_s" and not any(c in colonnes for c in candidats)
        ]
    return [c for c in COLONNES[nom] if c not in colonnes]


def _colonne(df: pd.DataFrame, role: str) -> str | None:
    for c in CANDIDATS_INVENTAIRE[role]:
        if c in df.columns:
            return c
    return None


def colonne_validite(episodes: pd.DataFrame, imposee: str | None) -> str | None:
    if imposee:
        if imposee not in episodes.columns:
            raise ErreurEntrees("colonne de validité des fantômes introuvable")
        return imposee
    for c in CANDIDATS_VALIDITE:
        if c in episodes.columns:
            return c
    return None


def _booleen(serie: pd.Series) -> pd.Series:
    def conv(v):
        if isinstance(v, bool | np.bool_):
            return bool(v)
        if isinstance(v, int | float | np.integer | np.floating):
            return bool(v) if not pd.isna(v) else False
        return str(v).strip().lower() in ("true", "vrai", "1", "oui", "yes", "ok")

    return serie.map(conv).astype(bool)


@dataclass
class Tables:
    rangs: pd.DataFrame
    episodes: pd.DataFrame
    inventaire: pd.DataFrame  # colonnes normalisées : eeg, onset_s, classe, duree_s
    eeg_inclus: pd.DataFrame
    durees: dict[str, dict[tuple[str, int], float]]  # type → (eeg, onset_ms) → durée
    colonne_validite: str | None


def lire_tables(
    racine: Path,
    colonne_validite_imposee: str | None = None,
    dossier_epochs: Path | None = None,
) -> Tables:
    brutes = {nom: lire_table(racine, nom, dossier_epochs) for nom in FICHIERS}
    for nom, df in brutes.items():
        manquantes = colonnes_manquantes(nom, list(df.columns))
        if manquantes:
            raise ErreurEntrees(
                f"{'/'.join(FICHIERS[nom])} : colonnes attendues manquantes : "
                + ", ".join(manquantes)
            )

    inv = brutes["inventaire"]
    c_duree = _colonne(inv, "duree_s")
    inventaire = pd.DataFrame(
        {
            "eeg": inv[_colonne(inv, "eeg")].map(cle_eeg),
            "onset_s": inv[_colonne(inv, "onset_s")].astype(float),
            "classe": inv[_colonne(inv, "classe")].map(normaliser_classe),
            "duree_s": inv[c_duree].astype(float).fillna(0.0) if c_duree else 0.0,
        }
    )

    durees: dict[str, dict[tuple[str, int], float]] = {}
    for k in (*TYPES_STIM, "faux"):
        df = brutes[f"epochs_{k}"]
        d: dict[tuple[str, int], float] = {}
        for f, o, du in zip(df["file"], df["onset_s"], df["duree_annot_s"], strict=True):
            d[(cle_eeg(f), onset_ms(o))] = float(du)
        durees[k] = d

    rangs = brutes["rangs"].copy()
    rangs["eeg"] = rangs["eeg"].map(cle_eeg)
    rangs["type"] = rangs["type"].map(normaliser_classe)
    episodes = brutes["episodes"].copy()
    episodes["eeg"] = episodes["eeg"].map(cle_eeg)
    episodes["evenement"] = episodes["evenement"].map(normaliser_classe)
    eeg_inclus = brutes["eeg_inclus"].copy()
    eeg_inclus["eeg"] = eeg_inclus["eeg"].map(cle_eeg)

    return Tables(
        rangs=rangs,
        episodes=episodes,
        inventaire=inventaire,
        eeg_inclus=eeg_inclus,
        durees=durees,
        colonne_validite=colonne_validite(episodes, colonne_validite_imposee),
    )


# --------------------------------------------------------------------------
# Candidats et éligibilité


def _stimulations(tables: Tables) -> pd.DataFrame:
    r = tables.rangs.copy()
    r["onset_ms"] = r["onset_s"].map(onset_ms)
    lignes = []
    for (eeg, oms), g in r.groupby(["eeg", "onset_ms"], sort=True):
        types = set(g["type"])
        if len(types) != 1:
            raise ErreurEntrees("une stimulation analysée porte plusieurs types")
        t = types.pop()
        if t not in TYPES_STIM:
            raise ErreurEntrees(f"type de stimulation inattendu dans les rangs : {t!r}")
        q = g.loc[g["feature"] == "I_R", "q"]
        lignes.append(
            {
                "eeg": eeg,
                "pid": str(g["pid"].iloc[0]),
                "categorie": t,
                "onset_ms": oms,
                "q_IR": float(q.iloc[0]) if len(q) else np.nan,
            }
        )
    return pd.DataFrame(lignes)


def _fantomes(tables: Tables) -> pd.DataFrame:
    e = tables.episodes
    f = e[e["evenement"] == "faux"].copy()
    if tables.colonne_validite:
        f = f[_booleen(f[tables.colonne_validite])]
    f["onset_ms"] = f["onset_s"].map(onset_ms)
    f = f.drop_duplicates(["eeg", "onset_ms"])
    return pd.DataFrame(
        {
            "eeg": f["eeg"].to_numpy(),
            "pid": f["pid"].astype(str).to_numpy(),
            "categorie": "fantome",
            "onset_ms": f["onset_ms"].to_numpy(),
            "q_IR": np.nan,
        }
    )


def _intervalle_distance(a0: float, a1: float, b0: np.ndarray, b1: np.ndarray) -> np.ndarray:
    return np.maximum(0.0, np.maximum(b0 - a1, a0 - b1))


def calculer_voisins(cands: pd.DataFrame, inventaire: pd.DataFrame) -> pd.DataFrame:
    """``voisin_s`` et ``voisin_affiche`` (§ 4.1), pour la clé seulement."""
    stims = inventaire[inventaire["classe"].isin(CLASSES_STIMULATION)]
    par_eeg = {eeg: g for eeg, g in stims.groupby("eeg")}
    voisin_s, voisin_affiche = [], []
    for eeg, cat, debut, fin in zip(
        cands["eeg"], cands["categorie"], cands["onset_s"], cands["fin_s"], strict=True
    ):
        g = par_eeg.get(eeg)
        if g is None or g.empty:
            voisin_s.append(np.nan)
            voisin_affiche.append(False)
            continue
        b0 = g["onset_s"].to_numpy(float)
        b1 = b0 + g["duree_s"].to_numpy(float)
        if cat != "fantome":
            # Hors de l'épisode lui-même : annotations qui commencent dans l'épisode.
            garde = ~((b0 >= debut - 0.0015) & (b0 <= fin + 0.0015))
            b0, b1 = b0[garde], b1[garde]
        if b0.size == 0:
            voisin_s.append(np.nan)
            voisin_affiche.append(False)
            continue
        d = _intervalle_distance(debut, fin, b0, b1)
        voisin_s.append(float(d.min()))
        voisin_affiche.append(bool((d <= FENETRE_AFFICHEE_S).any()))
    out = cands.copy()
    out["voisin_s"] = voisin_s
    out["voisin_affiche"] = voisin_affiche
    return out


@dataclass
class Candidats:
    table: pd.DataFrame  # tous les candidats, avec « eligible » et « motif_exclusion »
    infos_edf: dict[str, InfoEDF]
    eeg_sans_edf: list[str]
    colonne_validite: str | None

    @property
    def eligibles(self) -> pd.DataFrame:
        return self.table[self.table["eligible"]].reset_index(drop=True)


def construire_candidats(tables: Tables, dossier_edf: Path, lire_edf=lire_info_edf) -> Candidats:
    """Tous les événements analysés, avec leur éligibilité (§ 4.1)."""
    cands = pd.concat([_stimulations(tables), _fantomes(tables)], ignore_index=True)
    cands["onset_s"] = cands["onset_ms"] / 1000.0

    durees = []
    for eeg, cat, oms in zip(cands["eeg"], cands["categorie"], cands["onset_ms"], strict=True):
        table = tables.durees["faux" if cat == "fantome" else cat]
        durees.append(table.get((eeg, oms), np.nan))
    cands["duree_stim_s"] = durees
    cands["fin_s"] = cands["onset_s"] + cands["duree_stim_s"].fillna(0.0)

    inclus = dict(zip(tables.eeg_inclus["eeg"], tables.eeg_inclus["pid"].astype(str), strict=True))
    index = indexer_edf(dossier_edf)
    infos: dict[str, InfoEDF] = {}
    sans_edf = []
    for eeg in sorted(set(cands["eeg"]) & set(inclus)):
        if eeg in index:
            infos[eeg] = lire_edf(index[eeg])
        else:
            sans_edf.append(eeg)

    motifs = []
    for eeg, du, debut, fin in zip(
        cands["eeg"], cands["duree_stim_s"], cands["onset_s"], cands["fin_s"], strict=True
    ):
        info = infos.get(eeg)
        if eeg not in inclus:
            motifs.append("EEG non inclus")
        elif info is None:
            motifs.append("EDF introuvable")
        elif info.manquantes:
            motifs.append("voies manquantes")
        elif pd.isna(du) or du < 0:
            motifs.append("durée inconnue")
        elif debut - MARGE_TOTALE_S < 0 or fin + MARGE_TOTALE_S > info.duree_s:
            motifs.append("bord de l'enregistrement")
        else:
            motifs.append("")
    cands["motif_exclusion"] = motifs
    cands["eligible"] = cands["motif_exclusion"] == ""
    cands["pid"] = [inclus.get(e, p) for e, p in zip(cands["eeg"], cands["pid"], strict=True)]
    cands = calculer_voisins(cands, tables.inventaire)
    cands = cands.sort_values(["eeg", "onset_ms", "categorie"]).reset_index(drop=True)
    return Candidats(
        table=cands,
        infos_edf=infos,
        eeg_sans_edf=sans_edf,
        colonne_validite=tables.colonne_validite,
    )
