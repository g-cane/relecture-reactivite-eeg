"""Paquet .relec synthétique pour le test d'interopérabilité Python → navigateur (§ 9).

Écrit, dans un dossier temporaire donné en argument (jamais dans le dépôt) :
- ``paquet_interop.relec`` : quelques segments de signaux aléatoires ;
- ``verite_interop.json`` : mot de passe de test, plan, métadonnées attendues et
  SHA-256 du signal int16 de chaque segment, pour comparaison côté web.

Usage : python outils/generer_paquet_interop.py <dossier>
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from preparation import relec
from preparation.config import dans_le_depot

N_TOTAL = 3000
N_SEGMENTS = 7


def generer(dossier: Path) -> dict:
    dossier = Path(dossier)
    if dans_le_depot(dossier):
        raise SystemExit("le dossier de sortie doit être hors du dépôt")
    dossier.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261216)
    segments: dict[str, relec.SegmentClair] = {}
    for k in range(N_SEGMENTS):
        sid = relec.nouvel_identifiant()
        ecg = k % 3 != 0
        n_utile = int(rng.integers(N_TOTAL // 2, N_TOTAL + 1))
        d = np.zeros((relec.N_VOIES, N_TOTAL), dtype=np.int16)
        d[: 8 + ecg, :n_utile] = rng.integers(-32767, 32768, (8 + ecg, n_utile))
        segments[sid] = relec.SegmentClair(
            store_id=sid,
            donnees=d,
            echelles_uV=[round(float(x), 6) for x in rng.uniform(0.05, 0.5, 8)]
            + [0.7 if ecg else 1.0],
            ecg_present=ecg,
            i_t0=int(rng.integers(0, n_utile)),
            duree_stim_s=round(float(rng.uniform(0, 12)), 3),
            n_utile=n_utile,
        )
    ids = list(segments)
    plan = [
        {
            "rang": i + 1,
            "bloc": i // 3 + 1,
            "presentation_id": relec.nouvel_identifiant(),
            "store_id": sid,
            "entrainement": i == 0,
        }
        for i, sid in enumerate(ids)
    ]
    mdp = relec.generer_mot_de_passe()
    resume = relec.ecrire_paquet(
        dossier / "paquet_interop.relec",
        mdp,
        lecteur="L1",
        phase=1,
        version_app_attendue="0.0.0-test",
        plan=plan,
        config_lecture={"fs_cible_Hz": 256, "test": True},
        n_total=N_TOTAL,
        store_ids=ids,
        segment=segments.__getitem__,
    )
    verite = {
        "mot_de_passe": mdp,
        "sha256_paquet": hashlib.sha256(resume.chemin.read_bytes()).hexdigest(),
        "lecteur": "L1",
        "phase": 1,
        "plan": plan,
        "n_blocs_chiffres": resume.n_blocs_chiffres,
        "taille_bloc_chiffre": resume.taille_bloc_chiffre,
        "segments": {
            sid: {
                "sha256": hashlib.sha256(s.donnees.astype("<i2").tobytes()).hexdigest(),
                "ecg_present": s.ecg_present,
                "echelles_uV": s.echelles_uV,
                "i_t0": s.i_t0,
                "duree_stim_s": s.duree_stim_s,
                "n_utile": s.n_utile,
                "n_total": N_TOTAL,
            }
            for sid, s in segments.items()
        },
    }
    (dossier / "verite_interop.json").write_text(json.dumps(verite, indent=1), encoding="utf-8")
    return verite


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage : python outils/generer_paquet_interop.py <dossier>")
    generer(Path(sys.argv[1]))
