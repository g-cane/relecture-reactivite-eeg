#!/usr/bin/env python3
"""Générateur de base synthétique pour les tests (CAHIER_DES_CHARGES.md, § 9).

Produit, dans un dossier **hors du dépôt**, une base qui imite la structure
des vraies données sans en contenir aucune :

- des EDF+ synthétiques (une douzaine de 20 min par défaut, 8 voies EEG et
  ECG à 256 Hz, un EDF à 512 Hz), avec des libellés de voies variés, des
  voies en trop, une voie manquante, une voie plate, des annotations aux
  libellés variés, des stimulations rapprochées et d'autres près des bords ;
- les tables du pipeline avec les colonnes attendues (§ 3) : rangs, épisodes
  et fantômes, métadonnées d'époques, inventaire des annotations, EEG inclus ;
- un ``config_local.yaml`` de test, dont les paramètres du tirage sont tirés
  au hasard (valeurs arbitraires, sans rapport avec le protocole) ;
- ``verite_synthetique.json`` : la vérité de terrain du générateur (réponse
  simulée, artefact), utile aux tests de bout en bout.

Les codes patients synthétiques (motifs RC, PT, NEU) sont assemblés à
l'exécution : aucun n'apparaît en littéral dans le dépôt.

Utilisation :
    python preparation/generer_base_synthetique.py DOSSIER [--graine N]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from edfio import Edf, EdfAnnotation, EdfSignal, Patient, Recording

RACINE_DEPOT = Path(__file__).resolve().parents[1]

# Préfixes des codes synthétiques, assemblés à l'exécution (voir l'en-tête).
PREFIXE_RC = "R" + "C"
PREFIXE_PT = "P" + "T"
PREFIXE_NEU = "N" + "EU"

VOIES_EEG = ("Fp1", "Fp2", "T7", "C3", "C4", "T8", "O1", "O2")
TYPES_STIM = ("appel", "clap", "pince")
FEATURES = ("I_R", "P_R", "H_R")

LIBELLES = {
    "appel": ("appel prénom", "Appel du prénom", "APPEL", "appel D", "appel G", "Appel nom"),
    "clap": ("clap", "Clap", "claquement de mains", "CLAP x3"),
    "pince": ("pince", "Pince trapèze", "stim nociceptive", "PINCEMENT"),
    "mixte": ("appel + pince", "mixte"),
    "autre": ("aspiration", "soins", "mobilisation", "toux"),
    "ignoree": ("Impédance", "Calibration", "Montage"),
}
DUREES_S = {
    "appel": (2.0, 8.0),
    "clap": (0.5, 3.0),
    "pince": (5.0, 15.0),
    "mixte": (5.0, 12.0),
    "autre": (10.0, 60.0),
    "ignoree": (0.0, 1.0),
}

# Styles de libellés des voies EDF : (gabarit, renommer T7/T8 en T3/T4, majuscules).
STYLES_VOIES = (
    ("EEG {v}-REF", False, False),
    ("{v}", False, False),
    ("{v}", False, True),
    ("EEG {v}-Ref", True, False),
    ("{v}-A1A2", True, False),
)
LIBELLES_ECG = ("ECG", "EKG", "ECG1-ECG2", "POL ECG")


@dataclass
class Evenement:
    """Une annotation de l'EDF (stimulation ou autre), avec sa vérité simulée."""

    classe: str  # appel, clap, pince, mixte, autre, ignoree
    onset_s: float
    duree_s: float
    libelle: str
    analyse: bool = False  # retenu par le pipeline (appel, clap, pince seulement)
    reponse: str | None = None  # acceleration, ralentissement, sirpids
    artefact: str | None = None  # muscle, mouvement
    fenetre_valide: bool = True  # fantômes : episode_ok du pipeline


@dataclass
class ProfilEEG:
    eeg: str
    pid: str
    fs: int
    duree_s: float
    libelles_voies: dict[str, str]
    libelle_ecg: str | None
    voies_supplementaires: tuple[str, ...]
    voie_manquante: str | None
    voie_plate: str | None
    inclus: bool
    sans_clap: bool
    date_enregistrement: dt.date
    heure_debut: dt.time
    evenements: list[Evenement] = field(default_factory=list)
    fantomes: list[Evenement] = field(default_factory=list)


# --------------------------------------------------------------------------
# Profils (structure de la base)


def _profils(rng: np.random.Generator, n_eeg: int, duree_s: float) -> list[ProfilEEG]:
    if n_eeg < 8:
        raise ValueError("Il faut au moins 8 EEG pour couvrir tous les cas particuliers.")
    n_patients = max(4, round(n_eeg * 0.6))
    # Numérotations indépendantes : rien ne relie RC, NEU et PT.
    nums_pt = rng.choice(np.arange(1, 100), size=n_patients, replace=False)
    nums_rc = rng.choice(np.arange(1, 1000), size=n_eeg, replace=False)
    nums_neu = rng.choice(np.arange(1, 10000), size=n_eeg, replace=False)
    patient_de = sorted(i % n_patients for i in range(n_eeg))

    # Cas particuliers, à des indices fixes.
    i_512, i_manquante, i_plate, i_non_inclus = 3, 5, 6, 7
    sans_ecg = {2, n_eeg - 2}
    patient_sans_clap = patient_de[-1]

    profils = []
    for i in range(n_eeg):
        gabarit, t3t4, majuscules = STYLES_VOIES[i % len(STYLES_VOIES)]
        libelles = {}
        for v in VOIES_EEG:
            nom = {"T7": "T3", "T8": "T4"}.get(v, v) if t3t4 else v
            nom = nom.upper() if majuscules else nom
            libelles[v] = gabarit.format(v=nom)
        date = dt.date(2024, 1, 1) + dt.timedelta(days=int(rng.integers(0, 900)))
        suffixe_date = date.strftime("%Y%m%d") if i % 3 == 0 else ""
        eeg = f"{PREFIXE_RC}{nums_rc[i]:03d}_{PREFIXE_NEU}{nums_neu[i]}"
        if suffixe_date:
            eeg += f"_{suffixe_date}"
        p = patient_de[i]
        profils.append(
            ProfilEEG(
                eeg=eeg,
                pid=f"{PREFIXE_PT}{nums_pt[p]}",
                fs=512 if i == i_512 else 256,
                duree_s=duree_s,
                libelles_voies=libelles,
                libelle_ecg=None if i in sans_ecg else LIBELLES_ECG[i % len(LIBELLES_ECG)],
                voies_supplementaires=("Cz", "Pz") if i % 2 == 0 else ("A1",),
                voie_manquante="O2" if i == i_manquante else None,
                voie_plate="C4" if i == i_plate else None,
                inclus=i != i_non_inclus,
                sans_clap=p == patient_sans_clap,
                date_enregistrement=date,
                heure_debut=dt.time(int(rng.integers(0, 24)), int(rng.integers(0, 60))),
            )
        )
    return profils


def _placer_evenements(rng: np.random.Generator, profil: ProfilEEG, i: int) -> None:
    n = {
        "appel": int(rng.integers(4, 9)),
        "clap": 0 if profil.sans_clap else int(rng.integers(1, 4)),
        "pince": int(rng.integers(1, 4)),
        "mixte": int(rng.integers(0, 2)),
        "autre": int(rng.integers(1, 4)),
        "ignoree": int(rng.integers(0, 3)),
    }
    classes = [c for c, k in n.items() for _ in range(k)]
    rng.shuffle(classes)
    p_reactif = rng.uniform(0.2, 0.8)
    t = 20.0 if i == 0 else float(rng.uniform(5.0, 60.0))  # EEG 0 : stimulation au bord
    evenements = []
    for classe in classes:
        d_min, d_max = DUREES_S[classe]
        duree = round(float(rng.uniform(d_min, d_max)), 3)
        if t + duree > profil.duree_s - 5.0:
            break
        ev = Evenement(
            classe=classe,
            onset_s=round(t, 3),
            duree_s=duree,
            libelle=str(rng.choice(LIBELLES[classe])),
        )
        if classe in TYPES_STIM:
            ev.analyse = bool(rng.random() < 0.9)
            if ev.analyse and rng.random() < p_reactif:
                ev.reponse = str(
                    rng.choice(["acceleration", "ralentissement", "sirpids"], p=[0.5, 0.3, 0.2])
                )
            p_artefact = 0.3 if classe == "pince" else 0.15
            if rng.random() < p_artefact:
                ev.artefact = str(rng.choice(["muscle", "mouvement"]))
        evenements.append(ev)
        # Écarts variés : certains sont courts (stimulations rapprochées).
        t += duree + float(rng.uniform(15.0, 120.0))
    if i == 1:  # EEG 1 : un appel qui finit près de la fin de l'enregistrement
        evenements = [e for e in evenements if e.onset_s + e.duree_s < profil.duree_s - 60.0]
        evenements.append(
            Evenement("appel", round(profil.duree_s - 30.0, 3), 4.0, "appel prénom", analyse=True)
        )
    if i == 2:  # EEG 2 : une époque rejetée par le pipeline pour chaque type
        for t_stim in TYPES_STIM:
            ev = next((e for e in evenements if e.classe == t_stim), None)
            if ev is not None:
                ev.analyse, ev.reponse = False, None
    profil.evenements = evenements

    # Fantômes du pipeline : instants tirés selon les règles du pipeline, durée
    # empruntée à un épisode réel du même fichier.
    durees_reelles = [e.duree_s for e in evenements if e.classe in TYPES_STIM]
    n_vrais = sum(e.analyse for e in evenements)
    fantomes: list[Evenement] = []
    essais = 0
    n_cible = max(5, 3 * n_vrais) if durees_reelles else 0  # rien à emprunter : aucun fantôme
    while len(fantomes) < n_cible and essais < 10_000:
        essais += 1
        # Comme dans le pipeline : souvent une durée nulle, et un début calé sur un
        # échantillon (pas sur la milliseconde).
        duree = 0.0 if rng.random() < 0.4 else float(rng.choice(durees_reelles))
        u = float(rng.uniform(5.0, profil.duree_s - 5.0 - duree))
        onset = round(u * profil.fs) / profil.fs
        occupe = evenements + fantomes
        if any(
            onset < e.onset_s + e.duree_s + 20.0 and e.onset_s < onset + duree + 20.0
            for e in occupe
        ):
            continue
        fantomes.append(
            Evenement(
                "faux",
                onset,
                duree,
                "",
                analyse=True,
                fenetre_valide=bool(rng.random() < 0.95),
            )
        )
    profil.fantomes = sorted(fantomes, key=lambda e: e.onset_s)


# --------------------------------------------------------------------------
# Signaux


def _bruit_spectral(rng, n: int, fs: float, gain) -> np.ndarray:
    """Bruit gaussien mis en forme dans le domaine fréquentiel, d'écart type 1."""
    spectre = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1.0 / fs)
    x = np.fft.irfft(spectre * gain(f), n)
    return x / (x.std() + 1e-12)


def _rose(rng, n, fs):
    """Fond en 1/f (puissance en 1/f²), atténué au-delà de 30 Hz comme un EEG."""
    return _bruit_spectral(
        rng, n, fs, lambda f: np.exp(-0.5 * (f / 30.0) ** 2) / np.maximum(f, 0.5)
    )


def _bande(rng, n, fs, f0, largeur):
    return _bruit_spectral(rng, n, fs, lambda f: np.exp(-0.5 * ((f - f0) / largeur) ** 2))


def _enveloppe(t: np.ndarray, debut: float, duree: float, rampe: float = 1.0) -> np.ndarray:
    e = np.zeros_like(t)
    fin = debut + duree
    m = (t >= debut) & (t <= fin)
    e[m] = 1.0
    montee = (t >= debut) & (t < debut + rampe)
    e[montee] = 0.5 - 0.5 * np.cos(np.pi * (t[montee] - debut) / rampe)
    descente = (t > fin - rampe) & (t <= fin)
    e[descente] = 0.5 - 0.5 * np.cos(np.pi * (fin - t[descente]) / rampe)
    return e


def _ajouter_motifs(x: np.ndarray, fs: float, instants, motif, demi_largeur_s: float) -> None:
    """Ajoute ``motif(dt)`` autour de chaque instant, sur une fenêtre locale (rapide)."""
    k = int(np.ceil(demi_largeur_s * fs))
    for ti in instants:
        c = int(round(ti * fs))
        a, b = max(0, c - k), min(len(x), c + k + 1)
        if a < b:
            x[a:b] += motif(np.arange(a, b) / fs - ti)


# Poids des sources latentes (frontale, centrale, postérieure) par électrode.
POIDS = {
    "Fp1": (1.0, 0.3, 0.0),
    "Fp2": (1.0, 0.3, 0.0),
    "T7": (0.4, 0.6, 0.3),
    "C3": (0.3, 1.0, 0.3),
    "C4": (0.3, 1.0, 0.3),
    "T8": (0.4, 0.6, 0.3),
    "O1": (0.0, 0.3, 1.0),
    "O2": (0.0, 0.3, 1.0),
    "Cz": (0.3, 1.0, 0.2),
    "Pz": (0.1, 0.6, 0.8),
    "A1": (0.1, 0.2, 0.1),
}


def _signaux(rng: np.random.Generator, profil: ProfilEEG) -> tuple[dict, np.ndarray | None]:
    """Renvoie les voies EEG (µV, noms canoniques) et l'ECG (µV) éventuel."""
    fs, n = profil.fs, int(round(profil.fs * profil.duree_s))
    t = np.arange(n) / fs
    f_dominante = rng.uniform(1.5, 8.0)
    sources = [
        12.0 * _rose(rng, n, fs) + 15.0 * _bande(rng, n, fs, f_dominante, 1.0) for _ in range(3)
    ]

    # ECG : complexes QRS à fréquence variable.
    fc = rng.uniform(60.0, 110.0) / 60.0
    instants = np.cumsum(rng.normal(1.0 / fc, 0.03, size=int(profil.duree_s * fc * 1.2) + 2))
    instants = instants[instants < profil.duree_s]
    ecg = np.zeros(n)
    # Dérivée de gaussienne : complexe biphasique d'environ 800 µV crête à crête.
    _ajouter_motifs(
        ecg, fs, instants, lambda d: -800.0 * (d / 0.012) * np.exp(-0.5 * (d / 0.012) ** 2), 0.08
    )
    clignements = (
        np.cumsum(rng.uniform(5.0, 20.0, size=int(profil.duree_s / 5) + 1))
        if rng.random() < 0.6
        else []
    )

    voies = {}
    for v in (*VOIES_EEG, *profil.voies_supplementaires):
        w = POIDS[v]
        x = sum(wi * s for wi, s in zip(w, sources, strict=True))
        x = x + 5.0 * _rose(rng, n, fs) + 1.5 * rng.standard_normal(n)
        x += rng.uniform(1.0, 4.0) * np.sin(2 * np.pi * 50.0 * t + rng.uniform(0, 2 * np.pi))
        x += 0.004 * rng.uniform(0.5, 1.0) * ecg  # artefact ECG discret
        if v in ("Fp1", "Fp2"):
            _ajouter_motifs(
                x, fs, clignements, lambda d: 100.0 * np.exp(-0.5 * (d / 0.1) ** 2), 0.5
            )
        voies[v] = x

    for ev in profil.evenements:
        debut = ev.onset_s + rng.uniform(0.5, 2.0)
        # Topographie propre à chaque réponse : sans elle, une activité identique
        # sur toutes les électrodes s'annulerait dans les montages bipolaires.
        topo = {v: rng.uniform(0.2, 1.2) for v in voies}
        if ev.reponse is not None:
            e = _enveloppe(t, debut, rng.uniform(8.0, 30.0))
            if ev.reponse == "acceleration":
                rapide = 15.0 * _bande(rng, n, fs, rng.uniform(10.0, 18.0), 1.5)
                for v in voies:
                    voies[v] = voies[v] * (1.0 - 0.5 * e) + rapide * e * topo[v]
            elif ev.reponse == "ralentissement":
                lent = 60.0 * _bande(rng, n, fs, rng.uniform(1.0, 2.0), 0.4)
                for v in voies:
                    voies[v] = voies[v] + lent * e * topo[v]
            else:  # sirpids : pointes périodiques
                periode = 1.0 / rng.uniform(1.0, 2.0)
                train = np.zeros(n)
                _ajouter_motifs(
                    train,
                    fs,
                    np.arange(debut, debut + 20.0, periode),
                    lambda d: -120.0 * np.maximum(0.0, 1.0 - np.abs(d) / 0.04),
                    0.05,
                )
                for v in voies:
                    voies[v] = voies[v] + train * topo[v]
        if ev.artefact == "muscle":
            e = _enveloppe(t, debut, rng.uniform(1.0, 5.0), 0.2)
            for v in ("Fp1", "Fp2", "T7", "T8"):
                voies[v] = voies[v] + 30.0 * _bande(rng, n, fs, 45.0, 12.0) * e
        elif ev.artefact == "mouvement":
            e = _enveloppe(t, debut, rng.uniform(1.0, 4.0), 0.3)
            lent = 200.0 * _bande(rng, n, fs, 0.6, 0.3)
            for v in voies:
                voies[v] = voies[v] + lent * e * topo[v]

    if profil.voie_plate:
        voies[profil.voie_plate] = np.zeros(n)
    if profil.voie_manquante:
        del voies[profil.voie_manquante]
    return voies, (ecg if profil.libelle_ecg else None)


def _signal_edf(x: np.ndarray, fs: int, libelle: str, borne_min: float) -> EdfSignal:
    borne = max(borne_min, float(np.ceil(np.max(np.abs(x)) * 1.1)))
    return EdfSignal(
        x,
        fs,
        label=libelle,
        transducer_type="AgAgCl electrode",
        physical_dimension="uV",
        physical_range=(-borne, borne),
        prefiltering="HP:0.016Hz LP:70Hz",
    )


def _ecrire_edf(rng: np.random.Generator, profil: ProfilEEG, chemin: Path) -> None:
    voies, ecg = _signaux(rng, profil)
    signaux = []
    for v, x in voies.items():
        libelle = profil.libelles_voies.get(v, f"EEG {v}-REF")
        signaux.append(_signal_edf(x, profil.fs, libelle, 500.0))
    if ecg is not None:
        signaux.append(_signal_edf(ecg, profil.fs, profil.libelle_ecg, 2000.0))
    naissance = dt.date(1940, 1, 1) + dt.timedelta(days=int(rng.integers(0, 22000)))
    edf = Edf(
        signaux,
        patient=Patient(
            code=profil.pid,
            sex=str(rng.choice(["F", "M"])),
            birthdate=naissance,
            name=f"SYNTHETIQUE_{profil.pid}",
        ),
        recording=Recording(
            startdate=profil.date_enregistrement,
            hospital_administration_code=profil.eeg,
            investigator_technician_code="SYNTH",
            equipment_code="SYNTH",
        ),
        starttime=profil.heure_debut,
        data_record_duration=1.0,
        annotations=[EdfAnnotation(e.onset_s, e.duree_s, e.libelle) for e in profil.evenements],
    )
    edf.write(chemin)


# --------------------------------------------------------------------------
# Tables du pipeline


def _avec_bruit_flottant(rng, x: float) -> float:
    """Ajoute parfois une erreur d'arrondi : l'appariement se fait au millième.
    Un instant calé sur un échantillon est laissé tel quel (il peut tomber pile
    sur une demi-milliseconde)."""
    if abs(x * 1000.0 - round(x * 1000.0)) > 1e-6:
        return x
    return x + float(rng.choice([0.0, 0.0, 1e-7, -1e-7]))


def _tables(rng: np.random.Generator, profils: list[ProfilEEG]) -> dict[str, pd.DataFrame]:
    rangs, episodes, inventaire, metadonnees = [], [], [], {k: [] for k in (*TYPES_STIM, "faux")}
    for p in profils:
        compteur = dict.fromkeys(TYPES_STIM, 0)
        stims = sorted(
            (e for e in p.evenements if e.classe in (*TYPES_STIM, "mixte")),
            key=lambda e: e.onset_s,
        )
        for e in p.evenements:
            ignoree = e.classe == "ignoree"  # trace de relecture « Viewed »
            inventaire.append(
                {
                    "file": f"{p.eeg}.edf",
                    "source": "synthetique",
                    "onset_s": e.onset_s,
                    "duration_s": e.duree_s,
                    "description": e.libelle,
                    "ignoree": ignoree,
                    "type": str(rng.choice([*TYPES_STIM, "autre"])) if ignoree else e.classe,
                }
            )
        # Métadonnées : toutes les époques examinées par le pipeline ; seules
        # celles où episode_ok est vrai figurent dans les épisodes analysés.
        examines = sorted(
            [e for e in p.evenements if e.classe in TYPES_STIM] + p.fantomes,
            key=lambda e: e.onset_s,
        )
        n_episode = {"vrai": 0, "faux": 0}
        for e in examines:
            ok = e.analyse if e.classe in TYPES_STIM else e.fenetre_valide
            debut = _avec_bruit_flottant(rng, e.onset_s)
            ligne = {
                "file": f"{p.eeg}.edf",
                "onset_s": debut,
                "fin": debut + e.duree_s,
                "duree_annot_s": e.duree_s,
                "episode_ok": ok,
                "n_ok_pre": int(rng.integers(2, 5)) if ok else int(rng.integers(0, 2)),
                "n_ok_post": int(rng.integers(2, 5)) if ok else int(rng.integers(0, 2)),
                "fs_orig": p.fs,
            }
            if e.classe == "faux":
                avant = [s.onset_s + s.duree_s for s in stims if s.onset_s + s.duree_s <= e.onset_s]
                apres = [s.onset_s for s in stims if s.onset_s >= e.onset_s + e.duree_s]
                ligne["dt_prec_s"] = round(e.onset_s - max(avant), 3) if avant else np.nan
                ligne["dt_suiv_s"] = (
                    round(min(apres) - e.onset_s - e.duree_s, 3) if apres else np.nan
                )
            metadonnees[e.classe].append(ligne)
            if not ok:
                continue
            precedentes = [s for s in stims if s.onset_s < e.onset_s]
            prec = precedentes[-1] if precedentes else None
            evenement = "faux" if e.classe == "faux" else "vrai"
            n_episode[evenement] += 1
            episodes.append(
                {
                    "evenement": evenement,
                    "eeg": p.eeg,
                    "pid": p.pid,
                    "episode": n_episode[evenement],
                    "onset_s": _avec_bruit_flottant(rng, e.onset_s),
                    "type": e.classe,
                    "dt_prec_stim_s": (
                        round(e.onset_s - (prec.onset_s + prec.duree_s), 3) if prec else np.nan
                    ),
                    "type_prec_stim": prec.classe if prec else "",
                }
            )
            if e.classe in TYPES_STIM and p.inclus:  # rangs : EEG inclus seulement
                compteur[e.classe] += 1
                for feature in FEATURES:
                    if feature == "I_R":
                        q = rng.beta(5, 2) if e.reponse else rng.beta(2, 5)
                    else:
                        q = rng.uniform()
                    rangs.append(
                        {
                            "eeg": p.eeg,
                            "pid": p.pid,
                            "appel": compteur[e.classe],
                            "onset_s": _avec_bruit_flottant(rng, e.onset_s),
                            "feature": feature,
                            "q": round(float(q), 4),
                            "type": e.classe,
                        }
                    )
    tables = {
        "riemann/reactivite_P_rangs_appels_toutes.csv": pd.DataFrame(rangs),
        "riemann/reactivite_P_episodes_toutes.csv": pd.DataFrame(episodes),
        "riemann/inventaire_annotations.csv": pd.DataFrame(inventaire),
        "riemann/reactivite_P_eeg_toutes.csv": pd.DataFrame(
            [{"eeg": p.eeg, "pid": p.pid} for p in profils if p.inclus]
        ),
    }
    colonnes = ["file", "onset_s", "fin", "duree_annot_s", "episode_ok", "n_ok_pre",
                "n_ok_post", "fs_orig"]  # fmt: skip
    for k, lignes in metadonnees.items():
        cols = colonnes + (["dt_prec_s", "dt_suiv_s"] if k == "faux" else [])
        tables[f"epochs/{k}_10s_metadata.xlsx"] = pd.DataFrame(lignes, columns=cols)
    return tables


def _parametres_arbitraires(rng: np.random.Generator) -> dict:
    """Paramètres du tirage pour les tests : tirés au hasard, sans lien avec le protocole."""

    def r(a, b):
        return round(float(rng.uniform(a, b)), 2)

    return {
        "phase1": {"ratio_fantomes": r(0.2, 0.6), "part_doublons": r(0.05, 0.25)},
        "phase2": {
            "n_par_patient": 1,
            "types": ["clap", "pince"],
            "ratio_fantomes": r(0.2, 0.6),
            "part_doublons": r(0.05, 0.25),
            "part_ancres_phase1": r(0.2, 0.6),
        },
        "taille_bloc": int(rng.integers(4, 7)),
        "n_entrainement": int(rng.integers(2, 6)),
    }


# --------------------------------------------------------------------------
# Point d'entrée


def _verifier_dossier(dossier: Path) -> Path:
    dossier = dossier.resolve()
    if dossier == RACINE_DEPOT or RACINE_DEPOT in dossier.parents:
        raise ValueError(
            "Refus : la base synthétique ne doit jamais être écrite dans le dépôt. "
            "Choisissez un dossier temporaire extérieur."
        )
    if dossier.exists() and any(dossier.iterdir()):
        raise ValueError("Refus : le dossier cible existe et n'est pas vide.")
    return dossier


def generer(
    dossier: Path | str,
    graine: int = 0,
    n_eeg: int = 12,
    duree_s: float = 1200.0,
) -> dict:
    """Génère la base synthétique dans ``dossier`` et renvoie son manifeste."""
    dossier = _verifier_dossier(Path(dossier))
    graines = np.random.SeedSequence(graine).spawn(4)
    rng_structure, rng_signaux, rng_tables, rng_params = (np.random.default_rng(s) for s in graines)

    profils = _profils(rng_structure, n_eeg, duree_s)
    for i, p in enumerate(profils):
        _placer_evenements(rng_structure, p, i)

    dossier_edf = dossier / "edf"
    racine_pipeline = dossier / "pipeline"
    dossier_secret = dossier / "relecture_secret"
    for d in (dossier_edf, racine_pipeline / "riemann", racine_pipeline / "epochs", dossier_secret):
        d.mkdir(parents=True, exist_ok=True)

    for p in profils:
        _ecrire_edf(rng_signaux, p, dossier_edf / f"{p.eeg}.edf")

    for relatif, table in _tables(rng_tables, profils).items():
        chemin = racine_pipeline / relatif
        if chemin.suffix == ".csv":
            table.to_csv(chemin, index=False)
        else:
            table.to_excel(chemin, index=False)

    config = {
        "dossier_edf": str(dossier_edf),
        "racine_pipeline": str(racine_pipeline),
        "dossier_secret": str(dossier_secret),
        **_parametres_arbitraires(rng_params),
    }
    (dossier / "config_local.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )

    manifeste = {
        "graine": graine,
        "dossier_edf": str(dossier_edf),
        "racine_pipeline": str(racine_pipeline),
        "dossier_secret": str(dossier_secret),
        "config_local": str(dossier / "config_local.yaml"),
        "eeg": [
            {
                **{k: v for k, v in asdict(p).items() if k not in ("evenements", "fantomes")},
                "date_enregistrement": p.date_enregistrement.isoformat(),
                "heure_debut": p.heure_debut.isoformat(),
                "evenements": [asdict(e) for e in p.evenements],
                "fantomes": [asdict(e) for e in p.fantomes],
            }
            for p in profils
        ],
    }
    (dossier / "verite_synthetique.json").write_text(
        json.dumps(manifeste, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return manifeste


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Génère une base EEG synthétique de test.")
    parser.add_argument("dossier", type=Path, help="dossier cible, hors du dépôt, vide")
    parser.add_argument("--graine", type=int, default=0)
    parser.add_argument("--n-eeg", type=int, default=12)
    parser.add_argument("--duree-s", type=float, default=1200.0)
    args = parser.parse_args(argv)
    try:
        m = generer(
            args.dossier,
            graine=args.graine,
            n_eeg=args.n_eeg,
            duree_s=args.duree_s,
        )
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    print(f"Base synthétique écrite dans {args.dossier} ({len(m['eeg'])} EEG).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
