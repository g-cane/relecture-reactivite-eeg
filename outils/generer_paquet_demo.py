"""Paquet de démonstration ``paquet_demo.relec``, entièrement synthétique (§ 4.6 et § 6.1).

Signaux simulés (aucune donnée réelle) : activité de fond en 1/f, rythmes δ–θ, α
postérieur fluctuant, β frontal, secteur à 50 Hz, clignements, artefact musculaire,
ECG. Certains segments montrent une modification du fond qui commence peu après le
marqueur (t = 0, début de la stimulation), avec une latence propre à chaque scénario. Le
paquet contient un bloc d'entraînement (bloc 0) et deux blocs courts.

Usage : python outils/generer_paquet_demo.py <dossier> [--mot-de-passe XXXX-XXXX-XXXX-XXXX]
        [--lecteur CODE] [--version-attendue X.Y.Z]   (variantes pour les tests)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from scipy import signal

from preparation import relec
from preparation.config import (
    RACINE_DEPOT,
    charger_lecture,
    dans_le_depot,
    fenetre_echantillons,
)
from preparation.extraction import quantifier

NOM_PAQUET = "paquet_demo.relec"
MOT_DE_PASSE_DEMO = "ESSA-RELE-CTUR-DEMX"
LECTEUR_DEMO = "DEMO"
FS = 256.0

# Poids de chaque rythme par électrode (Fp1, Fp2, T3, C3, C4, T4, O1, O2).
POIDS_ALPHA = np.array([0.15, 0.15, 0.45, 0.5, 0.5, 0.45, 1.0, 1.0])
POIDS_BETA = np.array([1.0, 1.0, 0.5, 0.7, 0.7, 0.5, 0.3, 0.3])


#: Durée (s) de la modification simulée, à partir de sa latence.
DUREE_EFFET_S = 14.0


@dataclass(frozen=True)
class Scenario:
    latence_s: float  # début de la modification (ou de l'artefact musculaire) après t = 0
    ecg: bool
    effet: str  # "aucun", "attenuation", "ralentissement"
    clignements: bool = False
    muscle: bool = False


SCENARIOS = (
    Scenario(0.8, True, "attenuation"),
    Scenario(1.0, True, "aucun", clignements=True),
    Scenario(0.5, True, "attenuation", clignements=True),
    Scenario(1.0, False, "aucun"),
    Scenario(1.2, True, "ralentissement"),
    Scenario(0.7, True, "aucun", muscle=True),
    Scenario(1.0, True, "aucun"),
    Scenario(1.5, True, "attenuation"),
)
BLOCS = (0, 0, 1, 1, 1, 2, 2, 2)


def _bruit_rose(rng: np.random.Generator, n: int, k: int) -> np.ndarray:
    spectre = np.fft.rfft(rng.standard_normal((k, n)), axis=1)
    f = np.fft.rfftfreq(n, 1 / FS)
    f[0] = f[1]
    x = np.fft.irfft(spectre / np.sqrt(f), n, axis=1)
    return x / x.std(axis=1, keepdims=True)


def _bande(rng: np.random.Generator, n: int, k: int, f1: float, f2: float) -> np.ndarray:
    sos = signal.butter(3, [f1, f2], btype="bandpass", fs=FS, output="sos")
    x = signal.sosfiltfilt(sos, rng.standard_normal((k, n)), axis=1)
    return x / x.std(axis=1, keepdims=True)


def _enveloppe(rng: np.random.Generator, n: int) -> np.ndarray:
    lente = _bande(rng, n, 1, 0.05, 0.4)[0]
    return np.clip(1.0 + 0.45 * lente, 0.2, None)


def _ecg(rng: np.random.Generator, n: int) -> tuple[np.ndarray, np.ndarray]:
    t = np.arange(n) / FS
    x = np.zeros(n)
    qrs = np.zeros(n)
    battement = rng.uniform(0, 0.8)
    while battement < t[-1] + 1:
        for decalage, amplitude, largeur in (
            (-0.16, 120, 0.035),
            (-0.025, -60, 0.008),
            (0.0, 950, 0.011),
            (0.03, -220, 0.01),
            (0.26, 260, 0.055),
        ):
            x += amplitude * np.exp(-0.5 * ((t - battement - decalage) / largeur) ** 2)
        qrs += np.exp(-0.5 * ((t - battement) / 0.012) ** 2)
        battement += 60 / 76 + rng.normal(0, 0.03)
    x += 40 * _bande(rng, n, 1, 0.1, 0.5)[0] + 8 * rng.standard_normal(n)
    return x, qrs


def rampe_effet(t: np.ndarray, latence_s: float) -> np.ndarray:
    """Modulation de 0 à 1 : nulle avant ``latence_s``, montée d'une seconde, puis
    plateau jusqu'à ``latence_s + DUREE_EFFET_S`` et descente d'une seconde. Lissage
    causal : rien ne change avant la latence."""
    actif = ((t >= latence_s) & (t < latence_s + DUREE_EFFET_S)).astype(float)
    noyau = np.hanning(int(FS))
    return np.convolve(actif, noyau / noyau.sum(), "full")[: t.size]


def simuler(rng: np.random.Generator, s: Scenario, n: int, i_t0: int) -> np.ndarray:
    """Signaux en µV, (8 ou 9) × n, référence commune. Les tirages aléatoires ne
    dépendent ni de l'effet ni de l'artefact musculaire : à graine égale, seul ce
    qu'ils ajoutent change."""
    t = (np.arange(n) - i_t0) / FS
    rampe = rampe_effet(t, s.latence_s)

    fond = 9 * _bruit_rose(rng, n, 8) + 6 * _bruit_rose(rng, n, 1)
    theta = 9 * _bande(rng, n, 8, 3, 7) + 6 * _bande(rng, n, 1, 3, 7)
    delta = 7 * _bande(rng, n, 8, 0.8, 2.5)
    alpha = 22 * _bande(rng, n, 1, 8.5, 10.5) * _enveloppe(rng, n)
    alpha = alpha * POIDS_ALPHA[:, None] + 4 * _bande(rng, n, 8, 8.5, 10.5)
    beta = 4 * _bande(rng, n, 8, 15, 24) * POIDS_BETA[:, None]
    if s.effet == "attenuation":
        alpha *= 1 - 0.7 * rampe
        theta *= 1 - 0.5 * rampe
        beta *= 1 + 1.5 * rampe
    elif s.effet == "ralentissement":
        delta *= 1 + 4 * rampe
    secteur = rng.uniform(1, 5, (8, 1)) * np.sin(2 * np.pi * 50 * t + rng.uniform(0, 6.3, (8, 1)))
    x = fond + theta + delta + alpha + beta + secteur
    if s.clignements:
        for tc in rng.uniform(t[0] + 2, t[-1] - 2, 9):
            onde = 140 * np.exp(-0.5 * ((t - tc) / 0.12) ** 2)
            x[0] += onde
            x[1] += 0.9 * onde
    muscle = 18 * _bande(rng, n, 2, 25, 70)
    if s.muscle:
        fenetre = (t >= s.latence_s) & (t < s.latence_s + 6)
        x[[2, 5]] += muscle * fenetre
    if s.ecg:
        ecg, qrs = _ecg(rng, n)
        x[[2, 5]] += 4 * qrs
        return np.vstack([x, ecg])
    return x


#: Amplitude (µV) du motif de contrôle du sens du temps (``--dents-de-scie``).
AMPLITUDE_DENTS_UV = 60.0


def dents_de_scie(n: int, i_t0: int) -> np.ndarray:
    """Motif de contrôle, sur T3 seulement (8 × n, µV) : 0 avant −1 s, plateau de
    −1 s à 0, puis rampes croissantes d'une seconde qui retombent à 0. La première
    chute est exactement à t = 0 (échantillon ``i_t0``) ; elle reste visible malgré
    les filtres d'affichage, contrairement à une rampe lente."""
    t = (np.arange(n) - i_t0) / FS
    x = np.zeros((8, n))
    a = AMPLITUDE_DENTS_UV
    x[2] = np.where(t < -1, 0.0, np.where(t < 0, a, a * (t - np.floor(t))))
    return x


def generer(
    dossier: Path,
    mot_de_passe: str = MOT_DE_PASSE_DEMO,
    lecteur: str = LECTEUR_DEMO,
    version_attendue: str | None = None,
    motif_dents_de_scie: bool = False,
) -> dict:
    dossier = Path(dossier)
    if dans_le_depot(dossier):
        raise SystemExit("le dossier de sortie doit être hors du dépôt")
    dossier.mkdir(parents=True, exist_ok=True)
    lecture = charger_lecture()
    resolution = float(lecture["quantification"]["resolution_max_uV"])
    rng = np.random.default_rng(2026)
    i_t0, apres = fenetre_echantillons(lecture)
    n_total = i_t0 + apres
    segments: dict[str, relec.SegmentClair] = {}
    for s in SCENARIOS:
        x = dents_de_scie(n_total, i_t0) if motif_dents_de_scie else simuler(rng, s, n_total, i_t0)
        q, echelles = quantifier(x, resolution)
        donnees = np.zeros((relec.N_VOIES, n_total), dtype=np.int16)
        donnees[: q.shape[0]] = q
        ech = [float(e) for e in echelles] + [1.0] * (relec.N_VOIES - q.shape[0])
        sid = relec.nouvel_identifiant()
        segments[sid] = relec.SegmentClair(
            store_id=sid,
            donnees=donnees,
            echelles_uV=ech,
            ecg_present=s.ecg and not motif_dents_de_scie,
            i_t0=i_t0,
            n_utile=n_total,
            fs=FS,
        )
    plan = [
        {
            "rang": i + 1,
            "bloc": bloc,
            "presentation_id": relec.nouvel_identifiant(),
            "store_id": sid,
            "entrainement": bloc == 0,
        }
        for i, (sid, bloc) in enumerate(zip(segments, BLOCS, strict=True))
    ]
    version = json.loads((RACINE_DEPOT / "web" / "package.json").read_text(encoding="utf-8"))
    resume = relec.ecrire_paquet(
        dossier / NOM_PAQUET,
        mot_de_passe,
        lecteur=lecteur,
        phase=1,
        version_app_attendue=version_attendue or str(version["version"]),
        plan=plan,
        config_lecture=lecture,
        n_total=n_total,
        store_ids=list(segments),
        segment=segments.__getitem__,
    )
    sha = hashlib.sha256(resume.chemin.read_bytes()).hexdigest()
    (dossier / (NOM_PAQUET + ".sha256")).write_text(f"{sha}  {NOM_PAQUET}\n", encoding="utf-8")
    return {"chemin": resume.chemin, "plan": plan, "n_total": n_total, "sha256": sha}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Paquet de démonstration synthétique.")
    p.add_argument("dossier", type=Path)
    p.add_argument("--mot-de-passe", default=MOT_DE_PASSE_DEMO)
    p.add_argument("--lecteur", default=LECTEUR_DEMO)
    p.add_argument("--version-attendue", default=None)
    p.add_argument(
        "--dents-de-scie",
        action="store_true",
        help="motif de contrôle du sens du temps sur T3, à la place des signaux simulés",
    )
    args = p.parse_args(argv)
    generer(
        args.dossier,
        relec.normaliser_mot_de_passe(args.mot_de_passe),
        lecteur=args.lecteur,
        version_attendue=args.version_attendue,
        motif_dents_de_scie=args.dents_de_scie,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
