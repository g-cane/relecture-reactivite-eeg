"""Levée d'aveugle d'une phase (CAHIER_DES_CHARGES.md, § 7).

Deux temps, deux lancements :

1. **Verrou.** Le script lit les exports de L1, de L2 et du consensus (paquets
   reconnus par leur SHA-256), vérifie leurs chaînes d'empreintes et qu'ils sont
   complets (sauf ``--partiel``, consigné), puis écrit les SHA-256 des exports
   finaux dans ``engagements/verrou_phaseX.json``. Il s'arrête là : ce fichier doit
   être committé **avant** la fusion.
2. **Fusion.** Relancé avec les mêmes exports, une fois le verrou committé à
   l'identique, il fusionne les exports et la clé et écrit, dans le dossier secret :
   - ``releve_phaseX.csv`` : une ligne par présentation de la clé, avec les réponses
     de L1 et de L2 ; ``vu_avant_s`` et ``vu_apres_s`` sont les secondes de [−40 ; 0[
     et de [0 ; 40] réellement affichées (``suivi/portion.py``) ;
   - ``releve_long_phaseX.csv`` : une ligne par lecteur (L1, L2, CONS) et par
     présentation, avec la réponse, les types, l'artefact, les temps et les colonnes
     de la clé ;
   - ``consensus_phaseX.csv`` : une ligne par segment unique, avec la réponse de L1
     et de L2 à sa première présentation, celle du consensus s'il y a lieu, et la
     réponse finale (commune si L1 = L2, celle du consensus sinon) ;
   - ``journal_levee_phaseX.txt``.

Aucune statistique au-delà des effectifs. Rien n'est écrit dans le dépôt, sauf le
verrou (des empreintes seulement).

Usage, depuis la racine du dépôt :
    python suivi/lever_aveugle.py --phase 1 <dossier_des_exports> [--partiel]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from outils.verifier_absence_donnees import masquer
from preparation.config import RACINE_DEPOT, ErreurConfig, lire_config
from preparation.construire_paquets import (
    VERSION_CODE,
    ErreurPaquets,
    nom_paquet,
    verifier_entrees,
)
from suivi.discordances import LECTEUR_CONS, empreintes_engagees, nom_plan_cons
from suivi.exports import (
    ErreurExports,
    Lecture,
    charger,
    lecture_du_paquet,
    regrouper,
    sha256_fichier,
)

CHAMPS_RELEVE = (
    "rang",
    "reponse",
    "type_acceleration",
    "type_ralentissement",
    "type_sirpids",
    "type_autre",
    "autre_texte",
    "artefact",
    "duree_active_ms",
    "n_sessions",
    "n_pages_vues",
    "vu_avant_s",
    "vu_apres_s",
    "mm_par_s_final",
    "rouverte",
)
# Relevé long : champs de chaque réponse, puis les colonnes de la clé.
CHAMPS_RELEVE_LONG = (
    "rang",
    "reponse",
    "type_acceleration",
    "type_ralentissement",
    "type_sirpids",
    "type_autre",
    "autre_texte",
    "artefact",
    "t_affichage_ms",
    "t_validation_ms",
    "duree_active_ms",
    "n_sessions",
    "n_pages_vues",
    "vu_avant_s",
    "vu_apres_s",
    "mm_par_s_final",
    "rouverte",
)
# Colonnes de la clé propres à une présentation (et non au segment) : pour une
# présentation du consensus, elles sont vides, sauf le bloc, celui du plan CONS.
PROPRES_A_LA_PRESENTATION = (
    "presentation_id",
    "store_id",
    "bloc",
    "rang_L1",
    "rang_L2",
    "doublon_de",
    "ancre_phase1",
)
COLONNES_SEGMENT = ("presentation_id", "segment_id", "categorie", "eeg", "pid", "q_IR", "tertile_q")


class ErreurLevee(ValueError):
    """Levée d'aveugle refusée."""


def nom_verrou(phase: int) -> str:
    return f"verrou_phase{phase}.json"


def lectures_finales(
    config, sources: list[Path], dossier_engagements: Path, phase: int, partiel: bool
) -> tuple[dict[str, Lecture], dict[str, str], list[str]]:
    """Lectures de L1, L2 et CONS ; empreintes des paquets ; lectures incomplètes."""
    secret = config.dossier_secret
    lectures, illisibles = regrouper(charger(sources))
    if illisibles:
        raise ErreurExports("exports illisibles : " + ", ".join(x.nom for x in illisibles))
    paquets = dict(empreintes_engagees(dossier_engagements, phase))
    plan_cons = secret / nom_plan_cons(phase)
    if not plan_cons.is_file():
        raise ErreurLevee(
            f"plan_CONS_phase{phase}.csv introuvable : lancer d'abord suivi/discordances.py"
        )
    if len(pd.read_csv(plan_cons)) > 0:
        chemin = secret / "paquets" / nom_paquet(LECTEUR_CONS, phase)
        if not chemin.is_file():
            raise ErreurLevee("paquet de consensus introuvable dans le dossier secret")
        paquets[LECTEUR_CONS] = sha256_fichier(chemin)
    trouvees: dict[str, Lecture] = {}
    incompletes = []
    for lecteur, sha in paquets.items():
        if not any(y.lecteur == lecteur and y.sha256_paquet == sha for y in lectures):
            incompletes.append(f"{lecteur} : aucun export")
            continue
        x = lecture_du_paquet(lectures, lecteur, sha)  # refus si non intègre, même partiel
        if not x.complet:
            incompletes.append(f"{lecteur} : lecture incomplète")
        trouvees[lecteur] = x
    if incompletes and not partiel:
        raise ErreurLevee(
            "lectures incomplètes (--partiel pour passer outre, ce qui est consigné) :\n"
            + "\n".join(f"  - {e}" for e in incompletes)
        )
    return trouvees, paquets, incompletes


def contenu_verrou(phase: int, lectures: dict[str, Lecture], paquets: dict[str, str]) -> dict:
    sha: dict[str, str] = {}
    for lecteur, sha_paquet in sorted(paquets.items()):
        k = lecteur.lower()
        sha[f"paquet_{k}"] = sha_paquet
        if lecteur in lectures:
            x = lectures[lecteur]
            sha[f"export_{k}"] = sha256_fichier(x.final.chemin)
            sha[f"tete_{k}"] = str(x.final.contenu["empreinte_tete"])
    return {"phase": phase, "version_code": VERSION_CODE, "sha256": sha}


def verrou_committe(chemin: Path) -> bool:
    """Vrai si le fichier est identique à sa version du dernier commit de son dépôt."""
    try:
        top = subprocess.run(
            ["git", "-C", str(chemin.parent), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        rel = chemin.resolve().relative_to(Path(top).resolve()).as_posix()
        r = subprocess.run(
            ["git", "-C", top, "show", f"HEAD:{rel}"], capture_output=True, check=True
        )
    except (subprocess.CalledProcessError, ValueError, OSError):
        return False
    return r.stdout == chemin.read_bytes()


def _reponses_par_presentation(x: Lecture | None) -> dict[str, dict]:
    if x is None:
        return {}
    return {str(r["presentation_id"]): r for r in x.reponses if not r.get("entrainement")}


def releve_long(
    cle: pd.DataFrame, plan_cons: pd.DataFrame, lectures: dict[str, Lecture]
) -> pd.DataFrame:
    """Une ligne par lecteur (L1, L2, CONS) et par présentation : réponse, types,
    artefact, temps, puis les colonnes de la clé (celles du segment pour CONS)."""
    autres = [c for c in cle.columns if c not in ("presentation_id", "store_id")]
    colonnes = ["lecteur", "presentation_id", "store_id", *CHAMPS_RELEVE_LONG, *autres]
    lignes = []
    for lecteur in ("L1", "L2"):
        x = lectures.get(lecteur)
        par_pres = {str(r["presentation_id"]): r for r in (x.reponses if x else [])}
        for _, c in cle.iterrows():
            r = par_pres.get(c["presentation_id"], {})
            lignes.append(
                {"lecteur": lecteur, **{k: r.get(k, "") for k in CHAMPS_RELEVE_LONG}, **c.to_dict()}
            )
    premiere = cle[cle["doublon_de"] == ""].drop_duplicates("segment_id").set_index("segment_id")
    x = lectures.get(LECTEUR_CONS)
    par_store = {str(r["store_id"]): r for r in (x.reponses if x else [])}
    for _, ligne in plan_cons.iterrows():
        seg = premiere.loc[ligne["segment_id"]].to_dict() | {"segment_id": ligne["segment_id"]}
        seg |= {k: "" for k in PROPRES_A_LA_PRESENTATION}
        seg |= {
            "presentation_id": ligne["presentation_id"],
            "store_id": ligne["store_id"],
            "bloc": ligne["bloc"],
        }
        r = par_store.get(ligne["store_id"], {})
        lignes.append(
            {"lecteur": LECTEUR_CONS, **{k: r.get(k, "") for k in CHAMPS_RELEVE_LONG}, **seg}
        )
    return pd.DataFrame(lignes, columns=colonnes)


def fusionner(config, lectures: dict[str, Lecture], phase: int) -> dict[str, int]:
    secret = config.dossier_secret
    cle = pd.read_csv(secret / "cle_segments.csv", dtype=str, keep_default_na=False)
    cle = cle[cle["phase"] == str(phase)].reset_index(drop=True)
    par_pres = {k: _reponses_par_presentation(lectures.get(k)) for k in ("L1", "L2")}

    releve = cle.copy()
    for k in ("L1", "L2"):
        for champ in CHAMPS_RELEVE:
            releve[f"{k.lower()}_{champ}"] = [
                par_pres[k].get(p, {}).get(champ, "") for p in cle["presentation_id"]
            ]
    releve.to_csv(secret / f"releve_phase{phase}.csv", index=False)

    plan_cons = pd.read_csv(secret / nom_plan_cons(phase), dtype=str, keep_default_na=False)
    releve_long(cle, plan_cons, lectures).to_csv(
        secret / f"releve_long_phase{phase}.csv", index=False
    )
    cons_par_store = {
        str(r["store_id"]): str(r["reponse"])
        for r in (lectures[LECTEUR_CONS].reponses if LECTEUR_CONS in lectures else [])
    }
    cons_par_segment = {
        seg: cons_par_store[sid]
        for sid, seg in zip(plan_cons["store_id"], plan_cons["segment_id"], strict=True)
        if sid in cons_par_store
    }
    uniques = cle[(cle["doublon_de"] == "") & (cle["categorie"] != "entrainement")]
    lignes = []
    for _, u in uniques.iterrows():
        r1 = par_pres["L1"].get(u["presentation_id"], {}).get("reponse", "")
        r2 = par_pres["L2"].get(u["presentation_id"], {}).get("reponse", "")
        rc = cons_par_segment.get(u["segment_id"], "")
        if r1 and r1 == r2:
            finale, origine = r1, "accord"
        elif r1 and r2 and rc:
            finale, origine = rc, "consensus"
        else:
            finale, origine = "", "manquante"
        lignes.append(
            {
                **{c: u.get(c, "") for c in COLONNES_SEGMENT},
                "l1": r1,
                "l2": r2,
                "consensus": rc,
                "finale": finale,
                "origine": origine,
            }
        )
    consensus = pd.DataFrame(
        lignes,
        columns=[*COLONNES_SEGMENT, "l1", "l2", "consensus", "finale", "origine"],
    )
    consensus.to_csv(secret / f"consensus_phase{phase}.csv", index=False)
    return {
        "presentations": len(cle),
        "segments_uniques": len(consensus),
        "accords": int((consensus["origine"] == "accord").sum()),
        "consensus": int((consensus["origine"] == "consensus").sum()),
        "manquantes": int((consensus["origine"] == "manquante").sum()),
    }


def lever(
    config, sources: list[Path], dossier_engagements: Path, phase: int, partiel: bool = False
) -> dict:
    """Premier lancement : écrit le verrou. Lancement suivant, verrou committé : fusion."""
    verifier_entrees(config.dossier_secret, dossier_engagements)
    lectures, paquets, incompletes = lectures_finales(
        config, sources, dossier_engagements, phase, partiel
    )
    attendu = contenu_verrou(phase, lectures, paquets)
    chemin = dossier_engagements / nom_verrou(phase)
    journal = config.dossier_secret / f"journal_levee_phase{phase}.txt"
    entete = [
        f"date : {dt.datetime.now().isoformat(timespec='seconds')}",
        f"version du code : {VERSION_CODE}",
        f"phase : {phase}",
        f"partiel : {'oui' if partiel else 'non'}",
        *[f"  incomplet : {e}" for e in incompletes],
        "empreintes :",
        *[f"  {k} : {v}" for k, v in sorted(attendu["sha256"].items())],
    ]
    if not chemin.exists():
        date = dt.datetime.now(dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
        contenu = {**attendu, "date": date}
        chemin.write_text(json.dumps(contenu, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        journal.write_text(
            "\n".join([*entete, "verrou écrit ; fusion à faire"]) + "\n", encoding="utf-8"
        )
        return {"etape": "verrou", "chemin": chemin, "incompletes": incompletes}
    existant = json.loads(chemin.read_text(encoding="utf-8"))
    existant.pop("date", None)
    if existant != attendu:
        raise ErreurLevee(f"{nom_verrou(phase)} ne correspond pas aux exports fournis : refus.")
    if not verrou_committe(chemin):
        raise ErreurLevee(
            f"{nom_verrou(phase)} n'est pas committé à l'identique : committez-le avant la fusion."
        )
    effectifs = fusionner(config, lectures, phase)
    journal.write_text(
        "\n".join(
            [*entete, "fusion faite ; effectifs :", *[f"  {k} : {v}" for k, v in effectifs.items()]]
        )
        + "\n",
        encoding="utf-8",
    )
    return {"etape": "fusion", "effectifs": effectifs, "incompletes": incompletes}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Levée d'aveugle d'une phase (verrou, puis fusion).")
    p.add_argument("exports", type=Path, nargs="+", help="dossier(s) ou fichiers d'export")
    p.add_argument("--phase", type=int, choices=(1, 2), required=True)
    p.add_argument("--partiel", action="store_true", help="accepter des lectures incomplètes")
    p.add_argument("--config", type=Path, default=Path("config_local.yaml"))
    p.add_argument("--dossier-engagements", type=Path, default=RACINE_DEPOT / "engagements")
    args = p.parse_args(argv)
    try:
        config = lire_config(args.config)
        r = lever(config, args.exports, args.dossier_engagements, args.phase, args.partiel)
    except (ErreurConfig, ErreurPaquets, ErreurExports, ErreurLevee) as e:
        print(f"Erreur : {masquer(str(e))}", file=sys.stderr)
        return 2
    for e in r["incompletes"]:
        print(f"PARTIEL : {e}")
    if r["etape"] == "verrou":
        print(f"Verrou écrit : engagements/{r['chemin'].name}")
        print("Committez-le, puis relancez la même commande pour la fusion.")
    else:
        print(f"Fusion de la phase {args.phase} faite (dossier secret). Effectifs :")
        for k, v in r["effectifs"].items():
            print(f"  {k.replace('_', ' ')} : {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
