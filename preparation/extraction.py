"""Extraction des signaux (CAHIER_DES_CHARGES.md, § 4.5) et cache en clair.

Chaque segment est lu dans la fenêtre [début − 45 s ; fin + 45 s], rééchantillonné
à 256 Hz si besoin (``resample_poly``, filtre anti-repliement inclus), gardé en
référence d'enregistrement, moyenne retirée voie par voie.

Le cache (``cache_signaux_phaseX.h5``, dossier secret) contient les signaux en
µV (float32) avant quantification, indexés par identifiants aléatoires
seulement : ni code patient, ni nom de fichier, ni instant, ni catégorie.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
from scipy.signal import resample_poly

from preparation.entrees import ENCODAGE_ANNOTATIONS, NOM_AFFICHE, VOIES_EDF, InfoEDF

INT16_MAX = 32767
SEUIL_PLAT_UV = 0.1  # écart type en dessous duquel une voie est dite plate


@dataclass
class SegmentExtrait:
    donnees: np.ndarray  # float32, (n_voies, n_utile), µV
    voies: list[str]  # noms canoniques affichés (T3, T4…), puis « ECG » s'il existe
    fs: float
    i_t0: int
    duree_stim_s: float
    n_utile: int
    fs_origine: float
    voies_plates: list[str] = field(default_factory=list)


def facteurs_reechantillonnage(fs_origine: float, fs_cible: float) -> tuple[int, int]:
    r = Fraction(fs_cible).limit_denominator(10_000) / Fraction(fs_origine).limit_denominator(
        10_000
    )
    return r.numerator, r.denominator


class LecteurEDF:
    """Ouvre chaque EDF une fois, en ne gardant que les voies utiles."""

    def __init__(self) -> None:
        self._ouverts: dict[Path, object] = {}

    def raw(self, info: InfoEDF):
        import mne

        if info.chemin not in self._ouverts:
            utiles = [info.voies[v] for v in VOIES_EDF] + ([info.ecg] if info.ecg else [])
            self._ouverts[info.chemin] = mne.io.read_raw_edf(
                info.chemin,
                include=utiles,
                preload=False,
                encoding=ENCODAGE_ANNOTATIONS,
                verbose="ERROR",
            )
        return self._ouverts[info.chemin]


def extraire_segment(
    info: InfoEDF,
    onset_s: float,
    fin_s: float,
    fs_cible: float = 256.0,
    marge_s: float = 45.0,
    lecteur: LecteurEDF | None = None,
) -> SegmentExtrait:
    lecteur = lecteur or LecteurEDF()
    raw = lecteur.raw(info)
    fs = float(raw.info["sfreq"])
    i0 = int(round((onset_s - marge_s) * fs))
    i1 = int(round((fin_s + marge_s) * fs))
    if i0 < 0 or i1 > raw.n_times:
        raise ValueError("fenêtre d'extraction hors de l'enregistrement")
    libelles = [info.voies[v] for v in VOIES_EDF]
    noms = [NOM_AFFICHE.get(v, v) for v in VOIES_EDF]
    if info.ecg:
        libelles.append(info.ecg)
        noms.append("ECG")
    x = raw.get_data(picks=libelles, start=i0, stop=i1) * 1e6  # V → µV
    i_t0 = (onset_s * fs - i0) * fs_cible / fs
    if fs != fs_cible:
        up, down = facteurs_reechantillonnage(fs, fs_cible)
        x = resample_poly(x, up, down, axis=1)
    x = x - x.mean(axis=1, keepdims=True)
    plates = [nom for nom, v in zip(noms, x, strict=True) if float(np.std(v)) < SEUIL_PLAT_UV]
    return SegmentExtrait(
        donnees=x.astype(np.float32),
        voies=noms,
        fs=fs_cible,
        i_t0=int(round(i_t0)),
        duree_stim_s=float(fin_s - onset_s),
        n_utile=x.shape[1],
        fs_origine=fs,
        voies_plates=plates,
    )


def quantifier(x: np.ndarray, resolution_max_uv: float = 0.1) -> tuple[np.ndarray, np.ndarray]:
    """Quantification int16 avec une échelle par voie (µV par pas).

    L'échelle vaut ``resolution_max_uv`` sauf si l'amplitude l'interdit ; elle
    est alors élargie juste assez (ce que l'appelant consigne)."""
    amplitude = np.max(np.abs(x.astype(np.float64)), axis=1)
    echelles = np.maximum(resolution_max_uv, amplitude / INT16_MAX)
    q = np.clip(np.round(x / echelles[:, None]), -INT16_MAX, INT16_MAX).astype(np.int16)
    return q, echelles


def longueur_commune(durees_stim_s: list[float], fs: float = 256.0, marge_s: float = 45.0) -> int:
    """90 s plus la plus longue stimulation, en échantillons (marge d'arrondi incluse)."""
    return int(math.ceil((2 * marge_s + max(durees_stim_s)) * fs)) + 2


def extraire_tous(
    segments: pd.DataFrame,
    infos: dict[str, InfoEDF],
    fs_cible: float = 256.0,
    marge_s: float = 45.0,
) -> dict[str, SegmentExtrait]:
    """``segments`` : colonnes segment_id, eeg, onset_s, fin_s (un segment par ligne)."""
    lecteur = LecteurEDF()
    sortie: dict[str, SegmentExtrait] = {}
    for row in segments.sort_values(["eeg", "onset_s"]).itertuples():
        sortie[row.segment_id] = extraire_segment(
            infos[row.eeg], row.onset_s, row.fin_s, fs_cible, marge_s, lecteur
        )
    return sortie


def ecrire_cache(
    chemin: Path,
    extraits: dict[str, SegmentExtrait],
    presentations: pd.DataFrame,
    n_total: int,
) -> None:
    """``presentations`` : store_id, presentation_id, segment_id (aucune catégorie)."""
    frequences = {float(s.fs) for s in extraits.values()}
    if len(frequences) > 1:
        raise ValueError("segments à des fréquences différentes")
    fs = frequences.pop() if frequences else 256.0
    with h5py.File(chemin, "w", track_order=True) as f:
        f.attrs["fs"] = fs
        f.attrs["n_total"] = n_total
        g = f.create_group("segments", track_order=True)
        for seg_id in sorted(extraits):
            s = extraits[seg_id]
            d = g.create_dataset(seg_id, data=s.donnees)
            d.attrs["voies"] = s.voies
            d.attrs["i_t0"] = s.i_t0
            d.attrs["duree_stim_s"] = s.duree_stim_s
            d.attrs["n_utile"] = s.n_utile
        p = f.create_group("presentations")
        triees = presentations.sort_values("store_id")
        for col in ("store_id", "presentation_id", "segment_id"):
            p.create_dataset(col, data=np.array(triees[col].tolist(), dtype="S"))


def lire_cache(chemin: Path) -> tuple[dict[str, SegmentExtrait], pd.DataFrame, int]:
    with h5py.File(chemin, "r") as f:
        extraits = {}
        for seg_id, d in f["segments"].items():
            extraits[seg_id] = SegmentExtrait(
                donnees=d[()],
                voies=[str(v) for v in d.attrs["voies"]],
                fs=float(f.attrs["fs"]),
                i_t0=int(d.attrs["i_t0"]),
                duree_stim_s=float(d.attrs["duree_stim_s"]),
                n_utile=int(d.attrs["n_utile"]),
                fs_origine=float("nan"),
            )
        pres = pd.DataFrame(
            {c: [v.decode() for v in f["presentations"][c][()]] for c in f["presentations"]}
        )
        return extraits, pres, int(f.attrs["n_total"])
