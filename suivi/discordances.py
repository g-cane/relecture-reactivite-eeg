"""Discordances entre L1 et L2 et paquet de consensus (CAHIER_DES_CHARGES.md, § 6.6 et § 7).

Lit les exports de L1 et de L2 d'une phase (paquets reconnus par leur SHA-256, tel
qu'engagé dans ``engagements/phaseX.json``), vérifie leur intégrité et qu'ils sont
complets, puis retient les segments uniques dont les **premières** présentations
divergent (oui/non, oui/ininterprétable, non/ininterprétable). La première
présentation d'un segment est, pour chaque lecteur, celle qu'il a lue en premier.

Il en tire ``paquet_CONS_phaseX.relec``, à partir du cache des signaux, dans un nouvel
ordre et avec de nouveaux identifiants. Il n'utilise pas la clé : la correspondance
entre présentations et segments vient du cache. En phase 2, les segments déjà lus en
phase 1 (ancres) sont écartés.

Sorties, toutes dans le dossier secret :
- ``paquets/paquet_CONS_phaseX.relec`` ;
- ``plan_CONS_phaseX.csv`` : le plan, avec le segment de chaque présentation (vide
  s'il n'y a aucune discordance) ;
- ``mots_de_passe.txt`` : une ligne ajoutée (jamais affichée en console) ;
- ``journal_consensus_phaseX.txt`` : versions, SHA-256 des exports lus et du paquet.

Usage, depuis la racine du dépôt :
    python suivi/discordances.py --phase 1 <dossier_des_exports>
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import secrets
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import h5py
import numpy as np
import pandas as pd

from outils.verifier_absence_donnees import masquer
from preparation import relec
from preparation.config import RACINE_DEPOT, ErreurConfig, dans_le_depot, lire_config
from preparation.construire_paquets import (
    NOM_MOTS_DE_PASSE,
    VERSION_CODE,
    Cache,
    ErreurPaquets,
    motifs_interdits,
    nom_paquet,
    version_app,
)
from suivi.exports import (
    ErreurExports,
    Lecture,
    charger,
    lecture_du_paquet,
    regrouper,
    sha256_fichier,
)

LECTEUR_CONS = "CONS"


def nom_plan_cons(phase: int) -> str:
    return f"plan_CONS_phase{phase}.csv"


def nom_journal_cons(phase: int) -> str:
    return f"journal_consensus_phase{phase}.txt"


def empreintes_engagees(dossier_engagements: Path, phase: int) -> dict[str, str]:
    chemin = dossier_engagements / f"phase{phase}.json"
    if not chemin.is_file():
        raise ErreurPaquets(f"engagements/phase{phase}.json introuvable")
    emp = json.loads(chemin.read_text(encoding="utf-8")).get("sha256", {})
    sortie = {}
    for lecteur in ("L1", "L2"):
        sha = emp.get(f"paquet_{lecteur.lower()}")
        if not sha:
            raise ErreurPaquets(f"engagements/phase{phase}.json : paquet de {lecteur} non engagé")
        sortie[lecteur] = sha
    return sortie


def segments_du_cache(chemin: Path) -> dict[str, str]:
    """store_id → segment_id, d'après le cache d'une phase."""
    with h5py.File(chemin, "r") as f:
        p = f["presentations"]
        return {
            s.decode(): g.decode()
            for s, g in zip(p["store_id"][()], p["segment_id"][()], strict=True)
        }


def premieres_reponses(x: Lecture, segment_de: dict[str, str]) -> dict[str, str]:
    """segment_id → réponse à la présentation lue en premier (hors entraînement)."""
    sortie: dict[str, tuple[int, str]] = {}
    for r in x.reponses:
        if r.get("entrainement"):
            continue
        seg = segment_de.get(str(r["store_id"]))
        if seg is None:
            raise ErreurExports(f"{x.lecteur} : store_id inconnu du cache")
        rang = int(r["rang"])
        if seg not in sortie or rang < sortie[seg][0]:
            sortie[seg] = (rang, str(r["reponse"]))
    return {seg: rep for seg, (_, rep) in sortie.items()}


def discordants(l1: dict[str, str], l2: dict[str, str], ecartes: set[str]) -> list[str]:
    communs = (set(l1) & set(l2)) - ecartes
    return sorted(s for s in communs if l1[s] != l2[s])


def lectures_de_la_phase(
    sources: list[Path], dossier_engagements: Path, phase: int
) -> dict[str, Lecture]:
    """Lectures intègres et complètes de L1 et de L2 pour les paquets engagés."""
    lectures, _ = regrouper(charger(sources))
    engagees = empreintes_engagees(dossier_engagements, phase)
    sortie = {}
    for lecteur, sha in engagees.items():
        x = lecture_du_paquet(lectures, lecteur, sha)
        if not x.complet:
            raise ErreurExports(f"{lecteur} : lecture de la phase {phase} incomplète")
        sortie[lecteur] = x
    return sortie


def _ids_neufs(n: int, deja: set[str]) -> list[str]:
    sortie: list[str] = []
    while len(sortie) < n:
        i = relec.nouvel_identifiant()
        if i not in deja:
            deja.add(i)
            sortie.append(i)
    return sortie


def construire_cons(
    config, sources: list[Path], dossier_engagements: Path, phase: int, forcer: bool = False
) -> dict:
    secret = config.dossier_secret
    paquets = secret / "paquets"
    if dans_le_depot(paquets):
        raise ErreurPaquets("le dossier des paquets est dans le dépôt git : refus.")
    chemin_paquet = paquets / nom_paquet(LECTEUR_CONS, phase)
    chemin_plan = secret / nom_plan_cons(phase)
    if (chemin_paquet.exists() or chemin_plan.exists()) and not forcer:
        raise ErreurPaquets(
            f"le paquet de consensus de la phase {phase} existe déjà : refus (utilisez "
            "--forcer seulement s'il n'a pas été distribué)."
        )
    lectures = lectures_de_la_phase(sources, dossier_engagements, phase)
    segment_de = segments_du_cache(secret / f"cache_signaux_phase{phase}.h5")
    ecartes: set[str] = set()
    if phase == 2:
        ecartes = set(segments_du_cache(secret / "cache_signaux_phase1.h5").values())
    premieres = {k: premieres_reponses(x, segment_de) for k, x in lectures.items()}
    segs = discordants(premieres["L1"], premieres["L2"], ecartes)

    for f in (chemin_paquet, chemin_plan):
        f.unlink(missing_ok=True)
    rng = secrets.SystemRandom()
    rng.shuffle(segs)
    deja = set(segment_de) | {
        str(r["presentation_id"]) for x in lectures.values() for r in x.reponses
    }
    store_ids = _ids_neufs(len(segs), deja)
    pres_ids = _ids_neufs(len(segs), deja)
    taille_bloc = int(config.taille_bloc)
    plan = [
        {
            "rang": i + 1,
            "bloc": i // taille_bloc + 1,
            "presentation_id": pres_ids[i],
            "store_id": store_ids[i],
            "entrainement": False,
        }
        for i in range(len(segs))
    ]
    pd.DataFrame(
        [{**ligne, "segment_id": seg} for ligne, seg in zip(plan, segs, strict=True)],
        columns=["rang", "bloc", "presentation_id", "store_id", "entrainement", "segment_id"],
    ).to_csv(chemin_plan, index=False)
    sha_exports = {k: sha256_fichier(x.final.chemin) for k, x in lectures.items()}
    if not segs:
        _ecrire_journal(secret / nom_journal_cons(phase), phase, sha_exports, None, 0)
        return {"n": 0, "chemin": None, "sha256": None}

    # Un segment de consensus = le signal d'une présentation existante du même segment.
    source_de = {}
    for sid, seg in sorted(segment_de.items()):
        source_de.setdefault(seg, sid)
    nouveau_vers_source = {
        ligne["store_id"]: source_de[seg] for ligne, seg in zip(plan, segs, strict=True)
    }
    lecture = config.lecture
    resolution = float(lecture["quantification"]["resolution_max_uV"])
    cache = Cache(secret / f"cache_signaux_phase{phase}.h5", resolution, lecture)
    paquets.mkdir(parents=True, exist_ok=True)
    mdp = relec.generer_mot_de_passe()
    try:
        resume = relec.ecrire_paquet(
            chemin_paquet,
            mdp,
            lecteur=LECTEUR_CONS,
            phase=phase,
            version_app_attendue=version_app(),
            plan=plan,
            config_lecture=lecture,
            n_total=cache.n_total,
            store_ids=sorted(nouveau_vers_source),
            segment=lambda sid: dataclasses.replace(
                cache.segment(nouveau_vers_source[sid]), store_id=sid
            ),
        )
        ecarts = controler_cons(chemin_paquet, mdp, plan, cache, nouveau_vers_source, phase)
        ref = paquets / nom_paquet("L1", phase)
        if ref.is_file():
            taille_ref = relec.lire_entete(ref)[0]["taille_bloc_chiffre"]
            if taille_ref != resume.taille_bloc_chiffre:
                ecarts.append("taille de bloc différente de celle des paquets de la phase")
    finally:
        cache.fermer()
    if ecarts:
        chemin_paquet.unlink(missing_ok=True)
        chemin_plan.unlink(missing_ok=True)
        raise ErreurPaquets(
            "contrôles du paquet de consensus en échec :\n"
            + "\n".join(f"  - {e}" for e in sorted(set(ecarts)))
        )
    _ajouter_mot_de_passe(secret / NOM_MOTS_DE_PASSE, chemin_paquet.name, mdp)
    sha = sha256_fichier(chemin_paquet)
    _ecrire_journal(secret / nom_journal_cons(phase), phase, sha_exports, sha, len(segs))
    return {"n": len(segs), "chemin": chemin_paquet, "sha256": sha}


def controler_cons(
    chemin: Path, mdp: str, plan: list[dict], cache: Cache, source: dict[str, str], phase: int
) -> list[str]:
    """Déchiffrement d'essai : plan, lecteur, phase, signaux égaux au cache (§ 4.9)."""
    ecarts: list[str] = []
    p = relec.ouvrir_paquet(chemin, mdp)
    clair = p.entete_octets[len(relec.MAGIQUE) + 4 :].decode("ascii")
    ecarts += [f"{m} dans l'en-tête en clair" for m in motifs_interdits(clair)]
    ecarts += [f"{m} dans l'index" for m in motifs_interdits(json.dumps(p.index))]
    if p.index["plan"] != plan:
        ecarts.append("le plan déchiffré diffère du plan écrit")
    if (p.index["lecteur"], p.index["phase"]) != (LECTEUR_CONS, phase):
        ecarts.append("lecteur ou phase incorrects dans l'index")
    if set(p.index["blocs"]) != set(source):
        ecarts.append("store_id du paquet différents du plan")
        return ecarts
    for sid, meta, donnees in p.segments():
        ecarts += [f"{m} dans les métadonnées" for m in motifs_interdits(json.dumps(meta))]
        if sorted(meta) != sorted(relec.CLES_META):
            ecarts.append("métadonnées d'un segment non conformes")
            continue
        x, voies = cache.fenetre(source[sid])
        ech = np.array(meta["echelles_uV"])
        for i, v in enumerate(voies):
            k = relec.VOIES.index(v)
            if np.abs(donnees[k] * ech[k] - x[i].astype(np.float64)).max() > ech[k] / 2 + 1e-3:
                ecarts.append("signal déchiffré différent du cache")
                break
    return ecarts


def _ajouter_mot_de_passe(chemin: Path, nom: str, mdp: str) -> None:
    lignes = chemin.read_text(encoding="ascii").splitlines() if chemin.is_file() else []
    lignes = [x for x in lignes if x.split()[:1] != [nom]] + [f"{nom}  {mdp}"]
    chemin.write_text("".join(f"{x}\n" for x in sorted(lignes)), encoding="ascii")


def _ecrire_journal(
    chemin: Path, phase: int, sha_exports: dict[str, str], sha_paquet: str | None, n: int
) -> None:
    lignes = [
        f"date : {dt.datetime.now().isoformat(timespec='seconds')}",
        f"version du code : {VERSION_CODE} ; version d'application attendue : {version_app()}",
        f"phase : {phase}",
        "exports lus (derniers, SHA-256) :",
        *[f"  {k} : {v}" for k, v in sorted(sha_exports.items())],
        f"segments en discordance : {n}",
        f"paquet de consensus : {sha_paquet or 'aucun'}",
    ]
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Discordances L1/L2 et paquet de consensus.")
    p.add_argument("exports", type=Path, nargs="+", help="dossier(s) ou fichiers d'export")
    p.add_argument("--phase", type=int, choices=(1, 2), required=True)
    p.add_argument("--config", type=Path, default=Path("config_local.yaml"))
    p.add_argument("--forcer", action="store_true", help="reconstruire le paquet de consensus")
    p.add_argument("--dossier-engagements", type=Path, default=RACINE_DEPOT / "engagements")
    args = p.parse_args(argv)
    try:
        config = lire_config(args.config)
        r = construire_cons(config, args.exports, args.dossier_engagements, args.phase, args.forcer)
    except (ErreurConfig, ErreurPaquets, ErreurExports, relec.ErreurRelec) as e:
        print(f"Erreur : {masquer(str(e))}", file=sys.stderr)
        return 2
    if r["n"] == 0:
        print(f"Phase {args.phase} : aucune discordance ; pas de paquet de consensus.")
    else:
        print(f"Phase {args.phase} : {r['n']} segment(s) en discordance.")
        print(f"Paquet : {r['chemin'].name} ; SHA-256 : {r['sha256']}")
        print(f"Mot de passe ajouté à {NOM_MOTS_DE_PASSE} (dossier secret).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
