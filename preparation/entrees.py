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
    **{f"epochs_{k}": ("epochs", f"{k}_10s_metadata.xlsx") for k in (*TYPES_STIM, "faux")},
}

# Colonnes attendues (§ 3) ; les autres colonnes sont ignorées.
COLONNES_EPOCHS = (
    "file",
    "onset_s",
    "fin",
    "duree_annot_s",
    "episode_ok",
    "n_ok_pre",
    "n_ok_post",
    "fs_orig",
)
COLONNES = {
    "rangs": ("eeg", "pid", "appel", "onset_s", "feature", "q", "type"),
    "episodes": (
        "evenement", "eeg", "pid", "episode", "onset_s", "type", "dt_prec_stim_s",
        "type_prec_stim",
    ),
    "inventaire": ("file", "onset_s", "duration_s", "type", "ignoree"),
    "eeg_inclus": ("eeg", "pid"),
    **{f"epochs_{k}": COLONNES_EPOCHS for k in TYPES_STIM},
    "epochs_faux": (*COLONNES_EPOCHS, "dt_prec_s", "dt_suiv_s"),
}  # fmt: skip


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


def a_electrode(libelles: list[str], nom: str) -> bool:
    """Vrai si l'une des voies est l'électrode ``nom`` (« EEG Cz-REF » → Cz)."""
    for lib in libelles:
        s = _PREFIXES_VOIE.sub("", lib.strip())
        if re.split(r"[-–/ ]", s, maxsplit=1)[0].strip().upper() == nom.upper():
            return True
    return False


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


# Les annotations des EDF ne servent pas (l'inventaire vient du pipeline), mais MNE
# les décode à l'ouverture : latin-1 décode tout octet, accents compris, sans échec.
ENCODAGE_ANNOTATIONS = "latin1"


def lire_info_edf(chemin: Path) -> InfoEDF:
    import mne

    raw = mne.io.read_raw_edf(chemin, preload=False, encoding=ENCODAGE_ANNOTATIONS, verbose="ERROR")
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
    return [c for c in COLONNES[nom] if c not in colonnes]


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
    rangs: pd.DataFrame  # + colonne onset_ms
    episodes: pd.DataFrame  # + colonne onset_ms
    inventaire: pd.DataFrame  # colonnes normalisées : eeg, onset_s, classe, duree_s, ignoree
    eeg_inclus: pd.DataFrame
    meta: pd.DataFrame  # métadonnées des époques : source, eeg, onset_ms, onset_s, fin, …


def lire_tables(racine: Path, dossier_epochs: Path | None = None) -> Tables:
    brutes = {nom: lire_table(racine, nom, dossier_epochs) for nom in FICHIERS}
    for nom, df in brutes.items():
        manquantes = colonnes_manquantes(nom, list(map(str, df.columns)))
        if manquantes:
            raise ErreurEntrees(
                f"{'/'.join(FICHIERS[nom])} : colonnes attendues manquantes : "
                + ", ".join(manquantes)
            )

    inv = brutes["inventaire"]
    inventaire = pd.DataFrame(
        {
            "eeg": inv["file"].map(cle_eeg),
            "onset_s": inv["onset_s"].astype(float),
            "classe": inv["type"].map(normaliser_classe),
            "duree_s": inv["duration_s"].astype(float).fillna(0.0),
            "ignoree": _booleen(inv["ignoree"]),
        }
    )

    morceaux = []
    for k in (*TYPES_STIM, "faux"):
        df = brutes[f"epochs_{k}"]
        morceaux.append(
            pd.DataFrame(
                {
                    "source": k,
                    "eeg": df["file"].map(cle_eeg),
                    "onset_ms": df["onset_s"].map(onset_ms),
                    "onset_s": df["onset_s"].astype(float),
                    "fin": df["fin"].astype(float),
                    "duree_annot_s": df["duree_annot_s"].astype(float),
                    "episode_ok": _booleen(df["episode_ok"]),
                    "fs_orig": df["fs_orig"].astype(float),
                }
            )
        )
    meta = pd.concat(morceaux, ignore_index=True)

    rangs = brutes["rangs"].copy()
    rangs["eeg"] = rangs["eeg"].map(cle_eeg)
    rangs["type"] = rangs["type"].map(normaliser_classe)
    rangs["onset_ms"] = rangs["onset_s"].map(onset_ms)
    episodes = brutes["episodes"].copy()
    episodes["eeg"] = episodes["eeg"].map(cle_eeg)
    episodes["evenement"] = episodes["evenement"].map(normaliser_classe)
    episodes["type"] = episodes["type"].map(normaliser_classe)
    episodes["onset_ms"] = episodes["onset_s"].map(onset_ms)
    eeg_inclus = brutes["eeg_inclus"].copy()
    eeg_inclus["eeg"] = eeg_inclus["eeg"].map(cle_eeg)

    return Tables(
        rangs=rangs, episodes=episodes, inventaire=inventaire, eeg_inclus=eeg_inclus, meta=meta
    )


# --------------------------------------------------------------------------
# Épisodes analysés, appariement aux métadonnées


def _source_episode(episodes: pd.DataFrame) -> pd.Series:
    """Fichier de métadonnées d'un épisode : « faux » pour un fantôme, sinon son type."""
    return episodes["type"].where(episodes["evenement"] != "faux", "faux")


def episodes_analyses(tables: Tables) -> pd.DataFrame:
    """Un épisode analysé = une ligne distincte (source, eeg, onset_ms) des épisodes."""
    e = tables.episodes.assign(source=_source_episode(tables.episodes))
    e = e.drop_duplicates(["source", "eeg", "onset_ms"])
    inattendus = sorted(set(e["source"]) - {*TYPES_STIM, "faux"})
    if inattendus:
        raise ErreurEntrees(f"type d'épisode inattendu : {len(inattendus)} valeur(s)")
    out = pd.DataFrame(
        {
            "eeg": e["eeg"].to_numpy(),
            "pid": e["pid"].astype(str).to_numpy(),
            "categorie": e["source"].replace({"faux": "fantome"}).to_numpy(),
            "source": e["source"].to_numpy(),
            "onset_ms": e["onset_ms"].to_numpy(),
        }
    )
    r = tables.rangs[tables.rangs["feature"] == "I_R"]
    ir = pd.DataFrame(
        {"source": r["type"], "eeg": r["eeg"], "onset_ms": r["onset_ms"], "q_IR": r["q"]}
    )
    ir = _sans_doublons(ir, "rangs (feature I_R)")
    out = joindre(out, ir, "rangs (feature I_R)")
    out.loc[out["source"] == "faux", "q_IR"] = np.nan
    return out


CLE_JOINTURE = ["source", "eeg", "onset_ms"]


def _sans_doublons(df: pd.DataFrame, nom: str) -> pd.DataFrame:
    """Retire les lignes identiques ; refuse deux lignes de même clé qui diffèrent."""
    df = df.drop_duplicates()
    n = int(df.duplicated(CLE_JOINTURE, keep=False).sum())
    if n:
        raise ErreurEntrees(
            f"{nom} : {n} lignes partagent une même clé (fichier, EEG, onset_s au millième) "
            "avec des valeurs différentes"
        )
    return df


def joindre(gauche: pd.DataFrame, droite: pd.DataFrame, nom: str) -> pd.DataFrame:
    """Jointure à gauche sur (source, eeg, onset_ms), une ligne au plus de chaque côté."""
    try:
        out = gauche.merge(droite, on=CLE_JOINTURE, how="left", validate="one_to_one")
    except pd.errors.MergeError as e:
        raise ErreurEntrees(f"{nom} : jointure non bijective sur la clé") from e
    if len(out) != len(gauche):  # garde-fou : validate l'assure déjà
        raise ErreurEntrees(f"{nom} : la jointure a changé le nombre de lignes")
    return out


def _cles(df: pd.DataFrame, source: pd.Series) -> pd.Series:
    return pd.Series(list(zip(source, df["eeg"], df["onset_ms"], strict=True)), index=df.index)


def controles_appariement(tables: Tables) -> dict[str, int]:
    """Effectifs des incohérences entre tables (aucune ligne n'est renvoyée)."""
    meta = tables.meta
    cles_meta = set(_cles(meta, meta["source"]))
    ok_de = dict(zip(_cles(meta, meta["source"]), meta["episode_ok"], strict=True))
    r, e = tables.rangs, tables.episodes
    inclus = set(tables.eeg_inclus["eeg"])
    cles_r = _cles(r, r["type"])
    cles_e = _cles(e, _source_episode(e))
    vrais = e["evenement"] != "faux"
    vrais_e = set(cles_e[vrais])
    vrais_inclus = set(cles_e[vrais & e["eeg"].isin(inclus)])
    stims_r = set(cles_r)
    ecart_fin = (meta["fin"] - (meta["onset_s"] + meta["duree_annot_s"])).abs()
    ecart_fin = ecart_fin.fillna(np.inf)  # une valeur manquante compte comme un écart
    return {
        "rangs : lignes sans métadonnées": int((~cles_r.isin(cles_meta)).sum()),
        "épisodes : lignes sans métadonnées": int((~cles_e.isin(cles_meta)).sum()),
        "épisodes avec episode_ok faux": sum(not ok_de[k] for k in set(cles_e) if k in ok_de),
        "stimulations des rangs absentes des épisodes": len(stims_r - vrais_e),
        "épisodes réels d'EEG inclus absents des rangs": len(vrais_inclus - stims_r),
        "métadonnées en double (même fichier, EEG, instant)": int(
            meta.duplicated(["source", "eeg", "onset_ms"]).sum()
        ),
        "métadonnées où fin ≠ onset_s + duree_annot_s (> 1 ms ou manquant)": int(
            (ecart_fin > 1e-3).sum()
        ),
    }


def diagnostic_durees(tables: Tables) -> dict[str, dict[str, int | str]]:
    """Par fichier de métadonnées, pour les épisodes analysés seulement : effectifs
    des durées manquantes, négatives ou nulles, et de fin − onset_s par classe."""
    e = tables.episodes
    cles_e = set(_cles(e, _source_episode(e)))
    meta = tables.meta
    m = meta[_cles(meta, meta["source"]).isin(cles_e)]
    ep = pd.DataFrame(
        {"source": _source_episode(e), "eeg": e["eeg"], "onset_ms": e["onset_ms"],
         "onset_s_episodes": e["onset_s"].astype(float)}
    ).drop_duplicates(CLE_JOINTURE)  # fmt: skip
    m = m.merge(ep, on=CLE_JOINTURE, how="left", validate="many_to_one")
    sortie = {}
    for k in (*TYPES_STIM, "faux"):
        g = m[m["source"] == k]
        d = g["fin"] - g["onset_s"]
        d_ep = g["fin"] - g["onset_s_episodes"]
        ecart_onsets = (g["onset_s"] - g["onset_s_episodes"]).abs()
        sortie[k] = {
            "analysés": len(g),
            "fin manquante": int(g["fin"].isna().sum()),
            "duree_annot_s manquante": int(g["duree_annot_s"].isna().sum()),
            "duree_annot_s < 0": int((g["duree_annot_s"] < 0).sum()),
            "duree_annot_s = 0": int((g["duree_annot_s"] == 0).sum()),
            "fin − onset_s < −60 s": int((d < -60).sum()),
            "−60 ≤ fin − onset_s < 0 s": int(((d >= -60) & (d < 0)).sum()),
            "0 ≤ fin − onset_s ≤ 60 s": int(((d >= 0) & (d <= 60)).sum()),
            "fin − onset_s > 60 s": int((d > 60).sum()),
            "min de fin − onset_s (s)": f"{d.min():.1e}" if len(g) else "–",
            "min de fin − onset_s des épisodes (s)": f"{d_ep.min():.1e}" if len(g) else "–",
            "écart max d'onset_s, épisodes et métadonnées (s)": (
                f"{ecart_onsets.max():.1e}" if len(g) else "–"
            ),
        }
    return sortie


def _intervalle_distance(a0: float, a1: float, b0: np.ndarray, b1: np.ndarray) -> np.ndarray:
    return np.maximum(0.0, np.maximum(b0 - a1, a0 - b1))


def calculer_voisins(cands: pd.DataFrame, inventaire: pd.DataFrame) -> pd.DataFrame:
    """``voisin_s``, ``voisin_affiche`` et ``annotation_affichee`` (§ 4.1), pour la clé
    seulement.

    Annotations prises en compte : non ignorées ; de type stimulation pour
    ``voisin_s`` et ``voisin_affiche``, de tout type pour ``annotation_affichee``.
    Pour un vrai segment, les annotations qui commencent dans l'épisode sont exclues.
    """
    annots = inventaire
    if "ignoree" in annots:
        annots = annots[~annots["ignoree"].astype(bool)]
    par_eeg = {
        eeg: (
            g["onset_s"].to_numpy(float),
            g["onset_s"].to_numpy(float) + g["duree_s"].to_numpy(float),
            g["classe"].isin(CLASSES_STIMULATION).to_numpy(bool),
        )
        for eeg, g in annots.groupby("eeg")
    }
    vide = (np.empty(0), np.empty(0), np.empty(0, bool))
    voisin_s, voisin_affiche, annotation_affichee = [], [], []
    for eeg, cat, debut, fin in zip(
        cands["eeg"], cands["categorie"], cands["onset_s"], cands["fin_s"], strict=True
    ):
        b0, b1, stim = par_eeg.get(eeg, vide)
        if cat != "fantome" and b0.size:
            garde = ~((b0 >= debut - 0.0015) & (b0 <= fin + 0.0015))
            b0, b1, stim = b0[garde], b1[garde], stim[garde]
        d = _intervalle_distance(debut, fin, b0, b1) if b0.size else np.empty(0)
        ds = d[stim]
        voisin_s.append(float(ds.min()) if ds.size else np.nan)
        voisin_affiche.append(bool((ds <= FENETRE_AFFICHEE_S).any()))
        annotation_affichee.append(bool((d <= FENETRE_AFFICHEE_S).any()))
    out = cands.copy()
    out["voisin_s"] = voisin_s
    out["voisin_affiche"] = voisin_affiche
    out["annotation_affichee"] = annotation_affichee
    return out


@dataclass
class Candidats:
    table: pd.DataFrame  # tous les épisodes analysés, avec « eligible » et « motif_exclusion »
    infos_edf: dict[str, InfoEDF]
    eeg_sans_edf: list[str]

    @property
    def eligibles(self) -> pd.DataFrame:
        return self.table[self.table["eligible"]].reset_index(drop=True)


TOLERANCE_INSTANTS_S = 1e-3


def verifier_fins(joint: pd.DataFrame) -> None:
    """Contrôle des lignes jointes : fin ≥ onset_s (erreur, et non assert).

    Un écart de moins d'1 ms est un bruit d'écriture des nombres : fin est
    ramenée à onset_s. Au-delà, la préparation s'arrête."""
    ecart = joint["onset_s"] - joint["fin_s"]
    avant = ecart > TOLERANCE_INSTANTS_S
    if avant.any():
        n = joint.loc[avant, "source"].value_counts().sort_index()
        raise ErreurEntrees(
            "fin < onset_s après jointure aux métadonnées : "
            + ", ".join(f"{k} {v}" for k, v in n.items())
        )
    bruit = ecart > 0
    joint.loc[bruit, "fin_s"] = joint.loc[bruit, "onset_s"]


def construire_candidats(tables: Tables, dossier_edf: Path, lire_edf=lire_info_edf) -> Candidats:
    """Épisodes analysés (présents dans les épisodes du pipeline), avec leur éligibilité (§ 4.1)."""
    cands = episodes_analyses(tables)
    meta = _sans_doublons(
        tables.meta[[*CLE_JOINTURE, "onset_s", "fin", "episode_ok", "fs_orig"]], "métadonnées"
    )
    cands = joindre(cands, meta, "métadonnées")
    # onset_ms ne sert qu'à la clé : début et fin viennent de la même ligne de métadonnées.
    cands["onset_s"] = cands["onset_s"].fillna(cands["onset_ms"] / 1000.0)
    cands["fin_s"] = cands["fin"].astype(float)
    verifier_fins(cands)
    cands["duree_stim_s"] = cands["fin_s"] - cands["onset_s"]

    inclus = dict(zip(tables.eeg_inclus["eeg"], tables.eeg_inclus["pid"].astype(str), strict=True))
    index = indexer_edf(dossier_edf)
    infos: dict[str, InfoEDF] = {}
    sans_edf = []
    illisibles: set[str] = set()
    for eeg in sorted(set(cands["eeg"]) & set(inclus)):
        if eeg not in index:
            sans_edf.append(eeg)
            continue
        try:
            infos[eeg] = lire_edf(index[eeg])
        except Exception:  # noqa: BLE001 - EDF corrompu : écarté et compté, sans son nom
            illisibles.add(eeg)

    motifs = []
    for eeg, fin, ok, debut in zip(
        cands["eeg"], cands["fin_s"], cands["episode_ok"], cands["onset_s"], strict=True
    ):
        info = infos.get(eeg)
        if eeg not in inclus:
            motifs.append("EEG non inclus")
        elif eeg in illisibles:
            motifs.append("EDF illisible")
        elif info is None:
            motifs.append("EDF introuvable")
        elif pd.isna(fin):
            motifs.append("métadonnées introuvables")
        elif not bool(ok):
            motifs.append("incohérence : episode_ok faux")
        elif info.manquantes:
            motifs.append("voies manquantes")
        elif debut - MARGE_TOTALE_S < 0 or fin + MARGE_TOTALE_S > info.duree_s:
            motifs.append("bord de l'enregistrement")
        else:
            motifs.append("")
    cands["motif_exclusion"] = motifs
    cands["eligible"] = cands["motif_exclusion"] == ""
    cands["fin_s"] = cands["fin_s"].fillna(cands["onset_s"])
    cands["pid"] = [inclus.get(e, p) for e, p in zip(cands["eeg"], cands["pid"], strict=True)]
    cands = cands.drop(columns=["fin", "episode_ok", "source"])
    cands = calculer_voisins(cands, tables.inventaire)
    cands = cands.sort_values(["eeg", "onset_ms", "categorie"]).reset_index(drop=True)
    return Candidats(table=cands, infos_edf=infos, eeg_sans_edf=sans_edf)
