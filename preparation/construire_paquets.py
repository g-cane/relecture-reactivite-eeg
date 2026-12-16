"""Construction des paquets chiffrés ``.relec`` (CAHIER_DES_CHARGES.md, § 4.6, § 4.9 et § 5).

Aucun nouveau tirage : le script lit les sorties de ``preparer_segments.py`` dans le
dossier secret (clé, plans, caches), après avoir vérifié que leurs SHA-256
correspondent au journal de préparation et aux engagements. Il refuse en cas d'écart.

Sorties, toutes dans le dossier secret sauf les engagements :
- ``paquets/paquet_{L1,L2}_phase{1,2}.relec`` ;
- ``mots_de_passe.txt`` : un mot de passe par paquet (jamais affiché en console) ;
- ``journal_paquets.txt`` : versions, SHA-256 et contrôles ;
- ``engagements/phaseX.json`` (dans le dépôt) : SHA-256 des paquets ajoutés.

Usage, depuis la racine du dépôt :
    python preparation/construire_paquets.py
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import h5py
import numpy as np
import pandas as pd

from outils.verifier_absence_donnees import masquer
from preparation import relec
from preparation.config import (
    RACINE_DEPOT,
    ErreurConfig,
    dans_le_depot,
    fenetre_echantillons,
    lire_config,
)
from preparation.extraction import quantifier
from preparation.preparer_segments import (
    VERSION_CODE,
    _commit_git,
    _erreur_inattendue,
    sha256_fichier,
)

LECTEURS = ("L1", "L2")
PHASES = (1, 2)
NOM_MOTS_DE_PASSE = "mots_de_passe.txt"
NOM_JOURNAL = "journal_paquets.txt"

# § 4.9 : rien de tel ne doit apparaître dans l'en-tête ni dans le contenu déchiffré.
MOTIFS_INTERDITS = (
    ("code RC", re.compile(r"(?<![A-Za-z])RC\d{3}")),
    ("code PT", re.compile(r"(?<![A-Za-z])PT\d+")),
    ("code NEU", re.compile(r"(?<![A-Za-z])NEU\d+")),
    (
        "date",
        re.compile(r"\b(?:19|20)\d\d[-/.]\d\d[-/.]\d\d\b|\b\d\d[-/.]\d\d[-/.](?:19|20)\d\d\b"),
    ),
    ("heure", re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")),
    ("nom de fichier EDF", re.compile(r"\.edf\b", re.IGNORECASE)),
)


class ErreurPaquets(ValueError):
    """Entrées absentes, modifiées depuis la préparation, ou paquets déjà construits."""


def nom_paquet(lecteur: str, phase: int) -> str:
    return f"paquet_{lecteur}_phase{phase}.relec"


def version_app() -> str:
    pkg = json.loads((RACINE_DEPOT / "web" / "package.json").read_text(encoding="utf-8"))
    return str(pkg["version"])


# --------------------------------------------------------------------------
# Vérification des entrées


def empreintes_journal(chemin: Path) -> dict[str, str]:
    """SHA-256 consignés par ``preparer_segments.py`` (section « SHA-256 des sorties »)."""
    if not chemin.is_file():
        raise ErreurPaquets("journal_preparation.txt introuvable dans le dossier secret")
    lignes = chemin.read_text(encoding="utf-8").splitlines()
    try:
        debut = lignes.index("SHA-256 des sorties :")
    except ValueError as e:
        raise ErreurPaquets("journal de préparation sans section « SHA-256 des sorties »") from e
    sortie = {}
    for ligne in lignes[debut + 1 :]:
        m = re.fullmatch(r"\s+([0-9a-f]{64})\s+(\S+)", ligne)
        if not m:
            break
        sortie[m.group(2)] = m.group(1)
    return sortie


def verifier_entrees(secret: Path, dossier_engagements: Path) -> dict[int, dict]:
    """Contrôle les SHA-256 de la clé, des plans et des caches ; renvoie, par phase,
    les chemins utiles et l'engagement à compléter."""
    journal = empreintes_journal(secret / "journal_preparation.txt")
    a_verifier = ["cle_segments.csv"]
    for phase in PHASES:
        a_verifier += [f"plan_{lec}_phase{phase}.csv" for lec in LECTEURS]
        a_verifier.append(f"cache_signaux_phase{phase}.h5")
    ecarts = []
    for nom in a_verifier:
        chemin = secret / nom
        if nom not in journal:
            ecarts.append(f"{nom} : absent du journal de préparation")
        elif not chemin.is_file():
            ecarts.append(f"{nom} : fichier introuvable")
        elif sha256_fichier(chemin) != journal[nom]:
            ecarts.append(f"{nom} : SHA-256 différent de celui du journal de préparation")
    engagements = {}
    for phase in PHASES:
        chemin = dossier_engagements / f"phase{phase}.json"
        if not chemin.is_file():
            ecarts.append(f"engagements/phase{phase}.json : introuvable")
            continue
        eng = json.loads(chemin.read_text(encoding="utf-8"))
        emp = eng.get("sha256", {})
        attendus = {"cle_segments": "cle_segments.csv"}
        attendus |= {f"plan_{lec.lower()}": f"plan_{lec}_phase{phase}.csv" for lec in LECTEURS}
        for cle, nom in attendus.items():
            if emp.get(cle) != journal.get(nom):
                ecarts.append(f"engagements/phase{phase}.json : {cle} ne correspond pas")
        engagements[phase] = {"chemin": chemin, "contenu": eng}
    if ecarts:
        raise ErreurPaquets(
            "entrées modifiées depuis la préparation : refus.\n"
            + "\n".join(f"  - {e}" for e in ecarts)
        )
    return engagements


# --------------------------------------------------------------------------
# Lecture du cache et du plan


# Tolérance d'arrondi (échantillons) entre la fenêtre extraite et la fenêtre du paquet.
TOLERANCE_ECHANTILLONS = 2


class Cache:
    """Accès paresseux au cache h5 d'une phase (un segment à la fois).

    Chaque segment du paquet est la fenêtre fixe ``fenetre_echantillons`` autour du
    début de la stimulation : mêmes ``i_t0``, ``n_utile`` et ``n_total`` pour tous."""

    def __init__(self, chemin: Path, resolution_uV: float, lecture: dict) -> None:
        self._f = h5py.File(chemin, "r")
        self.fs = float(self._f.attrs["fs"])
        p = self._f["presentations"]
        self.segment_de = {
            s.decode(): g.decode()
            for s, g in zip(p["store_id"][()], p["segment_id"][()], strict=True)
        }
        self.resolution = resolution_uV
        self.avant, self.apres = fenetre_echantillons(lecture)
        self.n_total = self.avant + self.apres

    def fermer(self) -> None:
        self._f.close()

    def ids_segments(self) -> list[str]:
        return list(self._f["segments"])

    def attributs(self, seg_id: str) -> dict:
        d = self._f["segments"][seg_id]
        return {"i_t0": int(d.attrs["i_t0"]), "n_utile": int(d.attrs["n_utile"])}

    def brut(self, store_id: str) -> tuple[np.ndarray, list[str], dict]:
        seg_id = self.segment_de[store_id]
        d = self._f["segments"][seg_id]
        return d[()], [str(v) for v in d.attrs["voies"]], self.attributs(seg_id)

    def fenetre(self, store_id: str) -> tuple[np.ndarray, list[str]]:
        """Signal du cache (µV) sur la fenêtre fixe autour du début de la stimulation."""
        x, voies, a = self.brut(store_id)
        n, i_t0 = int(a["n_utile"]), int(a["i_t0"])
        debut, fin = i_t0 - self.avant, i_t0 + self.apres
        manque_avant, manque_apres = max(0, -debut), max(0, fin - n)
        if max(manque_avant, manque_apres) > TOLERANCE_ECHANTILLONS:
            raise ErreurPaquets("un segment du cache ne couvre pas la fenêtre du paquet")
        y = x[:, max(0, debut) : min(n, fin)]
        if manque_avant or manque_apres:
            y = np.pad(y, ((0, 0), (manque_avant, manque_apres)), mode="edge")
        return y, voies

    def segment(self, store_id: str) -> relec.SegmentClair:
        x, voies = self.fenetre(store_id)
        q, echelles = quantifier(x, self.resolution)
        donnees = np.zeros((relec.N_VOIES, self.n_total), dtype=np.int16)
        ech = [1.0] * relec.N_VOIES
        for i, v in enumerate(voies):
            k = relec.VOIES.index(v)
            donnees[k] = q[i]
            ech[k] = float(echelles[i])
        return relec.SegmentClair(
            store_id=store_id,
            donnees=donnees,
            echelles_uV=ech,
            ecg_present="ECG" in voies,
            i_t0=self.avant,
            n_utile=self.n_total,
            fs=self.fs,
        )


def compatibilite_lecture(cache: Cache, lecture: dict) -> list[str]:
    """Écarts entre ``config_lecture.yaml``, lu maintenant, et le cache extrait à la préparation.

    La fréquence doit être la même, et chaque segment doit couvrir la fenêtre affichée
    plus la marge de filtrage, avant et après le début de la stimulation.
    """
    fs = float(lecture["fs_cible_Hz"])
    if abs(cache.fs - fs) > 1e-9:
        return [f"fs_cible_Hz ({fs:g}) différent de celui du cache ({cache.fs:g})"]
    n_courts = 0
    for seg_id in cache.ids_segments():
        a = cache.attributs(seg_id)
        avant = a["i_t0"]
        apres = a["n_utile"] - a["i_t0"]
        if (
            avant < cache.avant - TOLERANCE_ECHANTILLONS
            or apres < cache.apres - TOLERANCE_ECHANTILLONS
        ):
            n_courts += 1
    if n_courts:
        return [
            f"{n_courts} segment(s) du cache ne couvrent pas la fenêtre affichée plus la marge "
            "de filtrage de config_lecture.yaml"
        ]
    return []


def lire_plan(chemin: Path) -> list[dict]:
    df = pd.read_csv(chemin, dtype={"presentation_id": str, "store_id": str})
    entr = df["entrainement"].astype(str).str.lower().isin(["true", "1", "vrai"])
    return [
        {
            "rang": int(r),
            "bloc": int(b),
            "presentation_id": p,
            "store_id": s,
            "entrainement": bool(e),
        }
        for r, b, p, s, e in zip(
            df["rang"], df["bloc"], df["presentation_id"], df["store_id"], entr, strict=True
        )
    ]


# --------------------------------------------------------------------------
# Contrôles (§ 4.9) par déchiffrement d'essai


def motifs_interdits(texte: str) -> list[str]:
    return [nom for nom, m in MOTIFS_INTERDITS if m.search(texte)]


def controler_paquet(
    chemin: Path, mot_de_passe: str, plan: list[dict], cache: Cache, lecteur: str, phase: int
) -> list[str]:
    ecarts: list[str] = []
    nom = chemin.name
    p = relec.ouvrir_paquet(chemin, mot_de_passe)
    clair_entete = p.entete_octets[len(relec.MAGIQUE) + 4 :].decode("ascii")
    for m in motifs_interdits(clair_entete):
        ecarts.append(f"{nom} : {m} dans l'en-tête en clair")
    if sorted(p.entete) != sorted(relec.CLES_ENTETE):
        ecarts.append(f"{nom} : en-tête non conforme")
    idx = p.index
    for m in motifs_interdits(json.dumps(idx, ensure_ascii=False)):
        ecarts.append(f"{nom} : {m} dans l'index déchiffré")
    if idx["plan"] != plan:
        ecarts.append(f"{nom} : le plan déchiffré diffère du plan du tirage")
    if (idx["lecteur"], idx["phase"]) != (lecteur, phase):
        ecarts.append(f"{nom} : lecteur ou phase incorrects dans l'index")
    if sorted(idx["blocs"].values()) != list(range(1, p.entete["n_blocs_chiffres"])):
        ecarts.append(f"{nom} : correspondance store_id → bloc incomplète")
    if set(idx["blocs"]) != set(cache.segment_de):
        ecarts.append(f"{nom} : les store_id du paquet diffèrent de ceux du cache")
        return ecarts
    for sid, meta, donnees in p.segments():
        for m in motifs_interdits(json.dumps(meta)):
            ecarts.append(f"{nom} : {m} dans les métadonnées d'un segment")
        if sorted(meta) != sorted(relec.CLES_META):
            ecarts.append(f"{nom} : métadonnées d'un segment non conformes")
            continue
        x, voies = cache.fenetre(sid)
        n = cache.n_total
        if (meta["n_utile"], meta["i_t0"], meta["n_total"]) != (n, cache.avant, n):
            ecarts.append(f"{nom} : métadonnées d'un segment différentes du cache")
            continue
        ech = np.array(meta["echelles_uV"])
        for i, v in enumerate(voies):
            k = relec.VOIES.index(v)
            ecart = np.abs(donnees[k, :n] * ech[k] - x[i, :n].astype(np.float64))
            # Quantification : demi-pas, plus la saturation éventuelle (jamais atteinte
            # puisque l'échelle s'élargit avec l'amplitude).
            if ecart.max(initial=0.0) > ech[k] / 2 + 1e-3:
                ecarts.append(f"{nom} : signal déchiffré différent du cache")
                break
        if np.any(donnees[:, n:]):
            ecarts.append(f"{nom} : remplissage non nul après la longueur utile")
        if meta["ecg_present"] != ("ECG" in voies):
            ecarts.append(f"{nom} : présence de l'ECG incohérente")
    return sorted(set(ecarts))


# --------------------------------------------------------------------------
# Construction


def construire(config, dossier_engagements: Path, forcer: bool = False) -> dict:
    secret = config.dossier_secret
    engagements = verifier_entrees(secret, dossier_engagements)
    dossier_paquets = secret / "paquets"
    if dans_le_depot(dossier_paquets):
        raise ErreurPaquets("le dossier des paquets est dans le dépôt git : refus.")
    lecture = config.lecture
    incompatibles = []
    for phase in PHASES:
        cache = Cache(secret / f"cache_signaux_phase{phase}.h5", 1.0, lecture)
        try:
            incompatibles += [f"phase {phase} : {e}" for e in compatibilite_lecture(cache, lecture)]
        finally:
            cache.fermer()
    if incompatibles:
        raise ErreurPaquets(
            "config_lecture.yaml est incompatible avec le cache de la préparation : refus.\n"
            + "\n".join(f"  - {e}" for e in incompatibles)
        )
    existants = sorted(dossier_paquets.glob("*.relec")) if dossier_paquets.is_dir() else []
    f_mdp = secret / NOM_MOTS_DE_PASSE
    if (existants or f_mdp.exists()) and not forcer:
        raise ErreurPaquets(
            "des paquets ou des mots de passe existent déjà : refus (utilisez --forcer "
            "seulement si aucun paquet n'a été distribué)."
        )
    dossier_paquets.mkdir(parents=True, exist_ok=True)
    for f in existants:
        f.unlink()

    resolution = float(lecture["quantification"]["resolution_max_uV"])
    version = version_app()
    mots_de_passe: dict[str, str] = {}
    resumes: dict[str, relec.ResumePaquet] = {}
    ecarts: list[str] = []
    for phase in PHASES:
        cache = Cache(secret / f"cache_signaux_phase{phase}.h5", resolution, lecture)
        try:
            for lecteur in LECTEURS:
                nom = nom_paquet(lecteur, phase)
                plan = lire_plan(secret / f"plan_{lecteur}_phase{phase}.csv")
                mdp = relec.generer_mot_de_passe()
                mots_de_passe[nom] = mdp
                resumes[nom] = relec.ecrire_paquet(
                    dossier_paquets / nom,
                    mdp,
                    lecteur=lecteur,
                    phase=phase,
                    version_app_attendue=version,
                    plan=plan,
                    config_lecture=lecture,
                    n_total=cache.n_total,
                    store_ids=sorted(cache.segment_de),
                    segment=cache.segment,
                )
                ecarts += controler_paquet(dossier_paquets / nom, mdp, plan, cache, lecteur, phase)
        finally:
            cache.fermer()
    tailles = {(r.taille_bloc_chiffre) for r in resumes.values()}
    if len(tailles) != 1:
        ecarts.append("les paquets n'ont pas tous la même taille de bloc")

    if ecarts:
        for f in dossier_paquets.glob("*.relec"):
            f.unlink()
        return {"ecarts": sorted(set(ecarts)), "resumes": {}, "empreintes": {}}

    f_mdp.write_text(
        "".join(f"{nom}  {mdp}\n" for nom, mdp in sorted(mots_de_passe.items())),
        encoding="ascii",
    )
    empreintes = {nom: sha256_fichier(r.chemin) for nom, r in resumes.items()}
    horodatage = dt.datetime.now(dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    for phase, eng in engagements.items():
        contenu = eng["contenu"]
        for lecteur in LECTEURS:
            contenu["sha256"][f"paquet_{lecteur.lower()}"] = empreintes[nom_paquet(lecteur, phase)]
        contenu["horodatage"] = horodatage
        eng["chemin"].write_text(json.dumps(contenu, indent=2) + "\n", encoding="utf-8")
    _ecrire_journal(secret / NOM_JOURNAL, resumes, empreintes, version)
    return {"ecarts": [], "resumes": resumes, "empreintes": empreintes}


def _ecrire_journal(chemin: Path, resumes: dict, empreintes: dict, version: str) -> None:
    import cryptography

    lignes = [
        f"date : {dt.datetime.now().isoformat(timespec='seconds')}",
        f"version du code : {VERSION_CODE} ; commit : {_commit_git() or 'inconnu'}",
        f"cryptography {cryptography.__version__} ; version d'application attendue : {version}",
        f"format : {relec.VERSION_FORMAT} ; {relec.KDF}, {relec.ITERATIONS} itérations ; "
        "AES-256-GCM",
        "",
        "paquets (blocs chiffrés × taille de bloc ; SHA-256) :",
        *[
            f"  {nom} : {r.n_blocs_chiffres} × {r.taille_bloc_chiffre} octets ; {empreintes[nom]}"
            for nom, r in sorted(resumes.items())
        ],
        "",
        "déchiffrement d'essai et contrôles (§ 4.9) : conformes",
    ]
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Construction des paquets chiffrés .relec.")
    parser.add_argument("--config", type=Path, default=Path("config_local.yaml"))
    parser.add_argument(
        "--forcer", action="store_true", help="reconstruire (nouveaux mots de passe)"
    )
    parser.add_argument(
        "--dossier-engagements",
        type=Path,
        default=RACINE_DEPOT / "engagements",
        help="où lire et compléter engagements/phaseX.json (par défaut : le dépôt)",
    )
    args = parser.parse_args(argv)
    try:
        config = lire_config(args.config)
        r = construire(config, args.dossier_engagements, forcer=args.forcer)
    except (ErreurConfig, ErreurPaquets, relec.ErreurRelec) as e:
        print(f"Erreur : {masquer(str(e))}", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001
        print(_erreur_inattendue(e), file=sys.stderr)
        return 3
    if r["ecarts"]:
        print("CONTRÔLES NON CONFORMES : aucun paquet n'est conservé.", file=sys.stderr)
        for e in r["ecarts"]:
            print(f"  - {masquer(e)}", file=sys.stderr)
        return 1
    print("Paquets construits (dossier secret, sous-dossier paquets) :")
    for nom, res in sorted(r["resumes"].items()):
        print(f"  {nom} : {res.taille_octets / 1e6:.0f} Mo")
    print("Déchiffrement d'essai et contrôles : conformes.")
    print(f"Mots de passe : {NOM_MOTS_DE_PASSE} (dossier secret) ; rien n'est affiché ici.")
    print(
        "Engagements complétés. Ne les committez qu'à la construction définitive : "
        "les deux phases ensemble, avant la distribution de la phase 1."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
