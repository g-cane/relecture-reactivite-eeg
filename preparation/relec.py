"""Format du paquet chiffré ``.relec`` (CAHIER_DES_CHARGES.md, § 5).

Disposition du fichier (entiers non signés, petit-boutistes sauf mention) :

    « RELEC1 » (6 octets) | longueur L de l'en-tête (uint32) | en-tête JSON (L octets)
    | bloc 0 (index) | bloc 1 | … | bloc n − 1

En clair, seulement : le mot magique et l'en-tête (``version_format``, ``kdf``,
``iterations``, ``sel``, ``taille_bloc_chiffre``, ``n_blocs_chiffres``). Le nombre
de blocs et la taille du fichier sont donc visibles ; rien d'autre.

Chaque bloc fait exactement ``taille_bloc_chiffre`` octets : IV (12) | chiffré | tag (16),
en AES-256-GCM. La clé est dérivée du mot de passe normalisé par PBKDF2-HMAC-SHA-256.

Données associées (AAD) :
- bloc 0 (index) : le mot magique, la longueur et l'en-tête en clair, octet pour octet ;
- bloc k ≥ 1 (segment) : identifiant du paquet (ASCII) ‖ k (uint32 gros-boutiste).

Clair d'un bloc (``taille_clair`` octets, identique pour tous les blocs) :
- index : longueur (uint32) | JSON | zéros ;
- segment : longueur (uint32) | JSON des métadonnées | zéros jusqu'à ``TAILLE_META``,
  puis le signal int16 en ``N_VOIES`` × ``n_total`` (voie par voie), complété par des zéros.
"""

from __future__ import annotations

import base64
import json
import re
import secrets
import struct
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

MAGIQUE = b"RELEC1"
VERSION_FORMAT = "2"
KDF = "PBKDF2-SHA256"
ITERATIONS = 600_000
OCTETS_SEL = 16
OCTETS_IV = 12
OCTETS_TAG = 16
OCTETS_CLE = 32
TAILLE_META = 4096  # octets réservés aux métadonnées d'un segment, longueur comprise

VOIES = ("Fp1", "Fp2", "T3", "C3", "C4", "T4", "O1", "O2", "ECG")
N_VOIES = len(VOIES)

# Identifiant de paquet : même alphabet que les autres identifiants (minuscules).
ALPHABET_ID = "abcdefghijkmnpqrstuvwxyz23456789"
LONGUEUR_ID = 10

# Mots de passe : 16 symboles d'un alphabet de 32 sans ambiguïté (ni 0, O, 1, l, I).
ALPHABET_MDP = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
LONGUEUR_MDP = 16

# Métadonnées d'un segment : ces clés, et aucune autre.
CLES_META = (
    "store_id",
    "fs",
    "voies",
    "ecg_present",
    "echelles_uV",
    "i_t0",
    "n_utile",
    "n_total",
)

CLES_ENTETE = (
    "version_format",
    "kdf",
    "iterations",
    "sel",
    "taille_bloc_chiffre",
    "n_blocs_chiffres",
)


class ErreurRelec(ValueError):
    """Paquet illisible, falsifié, ou mot de passe incorrect."""


class MotDePasseIncorrect(ErreurRelec):
    """L'index ne se déchiffre pas : mot de passe incorrect (ou en-tête modifié)."""


# --------------------------------------------------------------------------
# Mots de passe


def generer_mot_de_passe() -> str:
    """16 symboles tirés par ``secrets`` (80 bits), affichés en 4 groupes de 4."""
    brut = "".join(secrets.choice(ALPHABET_MDP) for _ in range(LONGUEUR_MDP))
    return "-".join(brut[i : i + 4] for i in range(0, LONGUEUR_MDP, 4))


def normaliser_mot_de_passe(saisie: str) -> str:
    """Majuscules ; espaces et tirets ignorés (même règle que l'application)."""
    s = re.sub(r"[\s\-‐‑‒–—―]", "", saisie).upper()
    if len(s) != LONGUEUR_MDP or any(c not in ALPHABET_MDP for c in s):
        raise ErreurRelec("mot de passe : 16 caractères de l'alphabet attendu")
    return s


def deriver_cle(mot_de_passe: str, sel: bytes, iterations: int = ITERATIONS) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=OCTETS_CLE, salt=sel, iterations=iterations)
    return kdf.derive(normaliser_mot_de_passe(mot_de_passe).encode("ascii"))


# --------------------------------------------------------------------------
# Blocs


@dataclass(frozen=True)
class SegmentClair:
    store_id: str
    donnees: np.ndarray  # int16, (N_VOIES, n_total)
    echelles_uV: list[float]  # µV par pas, une par voie (1.0 pour une voie absente)
    ecg_present: bool
    i_t0: int
    n_utile: int
    fs: float = 256.0


def taille_clair(n_total: int) -> int:
    return TAILLE_META + 2 * N_VOIES * n_total


def taille_bloc_chiffre(n_total: int) -> int:
    return OCTETS_IV + taille_clair(n_total) + OCTETS_TAG


def _avec_longueur(contenu: bytes, taille: int, quoi: str) -> bytes:
    if 4 + len(contenu) > taille:
        raise ErreurRelec(f"{quoi} trop grand pour un bloc ({len(contenu)} octets)")
    return struct.pack("<I", len(contenu)) + contenu + bytes(taille - 4 - len(contenu))


def _json(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("ascii")


def clair_segment(s: SegmentClair, n_total: int) -> bytes:
    if s.donnees.shape != (N_VOIES, n_total) or s.donnees.dtype != np.int16:
        raise ErreurRelec("segment : tableau int16 de forme (9, n_total) attendu")
    meta = {
        "store_id": s.store_id,
        "fs": float(s.fs),
        "voies": list(VOIES),
        "ecg_present": bool(s.ecg_present),
        "echelles_uV": [float(e) for e in s.echelles_uV],
        "i_t0": int(s.i_t0),
        "n_utile": int(s.n_utile),
        "n_total": int(n_total),
    }
    tete = _avec_longueur(_json(meta), TAILLE_META, "métadonnées du segment")
    return tete + s.donnees.astype("<i2", copy=False).tobytes(order="C")


def lire_clair_segment(clair: bytes) -> tuple[dict, np.ndarray]:
    (n,) = struct.unpack_from("<I", clair, 0)
    meta = json.loads(clair[4 : 4 + n].decode("ascii"))
    donnees = np.frombuffer(clair, dtype="<i2", offset=TAILLE_META).reshape(N_VOIES, -1)
    return meta, donnees


def aad_segment(id_paquet: str, numero: int) -> bytes:
    return id_paquet.encode("ascii") + struct.pack(">I", numero)


def _chiffrer(aes: AESGCM, clair: bytes, aad: bytes) -> bytes:
    iv = secrets.token_bytes(OCTETS_IV)
    return iv + aes.encrypt(iv, clair, aad)


def _dechiffrer(aes: AESGCM, bloc: bytes, aad: bytes) -> bytes:
    return aes.decrypt(bloc[:OCTETS_IV], bloc[OCTETS_IV:], aad)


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


def motifs_interdits(texte: str) -> list[str]:
    return [nom for nom, m in MOTIFS_INTERDITS if m.search(texte)]


def nouveau_sel() -> bytes:
    """Sel tiré au hasard ; tiré à nouveau tant que sa forme base64, écrite en clair dans
    l'en-tête, contient un motif interdit (§ 4.9)."""
    while True:
        sel = secrets.token_bytes(OCTETS_SEL)
        if not motifs_interdits(base64.b64encode(sel).decode("ascii")):
            return sel


def nouvel_identifiant() -> str:
    return "".join(secrets.choice(ALPHABET_ID) for _ in range(LONGUEUR_ID))


# --------------------------------------------------------------------------
# Écriture


@dataclass(frozen=True)
class ResumePaquet:
    chemin: Path
    id_paquet: str
    n_blocs_chiffres: int
    taille_bloc_chiffre: int
    taille_octets: int


def ecrire_paquet(
    chemin: Path,
    mot_de_passe: str,
    *,
    lecteur: str,
    phase: int,
    version_app_attendue: str,
    plan: list[dict],
    config_lecture: dict,
    n_total: int,
    store_ids: Iterable[str],
    segment: Callable[[str], SegmentClair],
    iterations: int = ITERATIONS,
) -> ResumePaquet:
    """Écrit un paquet bloc par bloc (jamais tout en mémoire).

    ``segment(store_id)`` fournit le clair de chaque segment à la demande. Les
    segments sont rangés dans le fichier dans un ordre tiré au hasard."""
    ids = list(store_ids)
    if len(set(ids)) != len(ids):
        raise ErreurRelec("store_id en double")
    if {p["store_id"] for p in plan} != set(ids):
        raise ErreurRelec("le plan et les segments ne portent pas les mêmes store_id")
    ordre = ids[:]
    for i in range(len(ordre) - 1, 0, -1):  # Fisher-Yates avec un tirage cryptographique
        j = secrets.randbelow(i + 1)
        ordre[i], ordre[j] = ordre[j], ordre[i]
    numero = {sid: k + 1 for k, sid in enumerate(ordre)}

    sel = nouveau_sel()
    entete = {
        "version_format": VERSION_FORMAT,
        "kdf": KDF,
        "iterations": int(iterations),
        "sel": base64.b64encode(sel).decode("ascii"),
        "taille_bloc_chiffre": taille_bloc_chiffre(n_total),
        "n_blocs_chiffres": len(ids) + 1,
    }
    entete_octets = _json(entete)
    prefixe = MAGIQUE + struct.pack("<I", len(entete_octets)) + entete_octets

    id_paquet = nouvel_identifiant()
    index = {
        "version_format": VERSION_FORMAT,
        "id_paquet": id_paquet,
        "lecteur": lecteur,
        "phase": int(phase),
        "version_app_attendue": version_app_attendue,
        "plan": plan,
        "blocs": {sid: numero[sid] for sid in sorted(ids)},
        "config_lecture": config_lecture,
        "geometrie": {"n_voies": N_VOIES, "n_total": int(n_total), "taille_meta": TAILLE_META},
    }
    aes = AESGCM(deriver_cle(mot_de_passe, sel, iterations))
    taille = taille_clair(n_total)
    chemin = Path(chemin)
    with open(chemin, "wb") as f:
        f.write(prefixe)
        f.write(_chiffrer(aes, _avec_longueur(_json(index), taille, "index"), prefixe))
        for sid in ordre:
            s = segment(sid)
            if s.store_id != sid:
                raise ErreurRelec("segment fourni pour un autre store_id")
            f.write(_chiffrer(aes, clair_segment(s, n_total), aad_segment(id_paquet, numero[sid])))
    taille_fichier = chemin.stat().st_size
    attendu = len(prefixe) + entete["n_blocs_chiffres"] * entete["taille_bloc_chiffre"]
    if taille_fichier != attendu:
        raise ErreurRelec("taille du paquet inattendue")
    return ResumePaquet(
        chemin, id_paquet, entete["n_blocs_chiffres"], entete["taille_bloc_chiffre"], taille_fichier
    )


# --------------------------------------------------------------------------
# Lecture (déchiffrement d'essai, contrôles)


@dataclass
class PaquetOuvert:
    chemin: Path
    entete: dict
    entete_octets: bytes  # mot magique, longueur et en-tête : AAD de l'index
    index: dict
    _aes: AESGCM

    @property
    def debut_blocs(self) -> int:
        return len(self.entete_octets)

    def bloc_chiffre(self, numero: int) -> bytes:
        t = self.entete["taille_bloc_chiffre"]
        with open(self.chemin, "rb") as f:
            f.seek(self.debut_blocs + numero * t)
            bloc = f.read(t)
        if len(bloc) != t:
            raise ErreurRelec("paquet tronqué")
        return bloc

    def segment(self, store_id: str) -> tuple[dict, np.ndarray]:
        numero = self.index["blocs"][store_id]
        try:
            clair = _dechiffrer(
                self._aes,
                self.bloc_chiffre(numero),
                aad_segment(self.index["id_paquet"], numero),
            )
        except InvalidTag as e:
            raise ErreurRelec("bloc de segment falsifié, déplacé ou corrompu") from e
        meta, donnees = lire_clair_segment(clair)
        if not isinstance(meta, dict) or sorted(meta) != sorted(CLES_META):
            raise ErreurRelec("métadonnées de segment non conformes")
        if meta.get("store_id") != store_id:
            raise ErreurRelec("le bloc ne correspond pas au store_id attendu")
        return meta, donnees

    def segments(self) -> Iterator[tuple[str, dict, np.ndarray]]:
        for sid in self.index["blocs"]:
            meta, donnees = self.segment(sid)
            yield sid, meta, donnees


def lire_entete(chemin: Path) -> tuple[dict, bytes]:
    with open(chemin, "rb") as f:
        debut = f.read(len(MAGIQUE) + 4)
        if len(debut) < len(MAGIQUE) + 4 or debut[: len(MAGIQUE)] != MAGIQUE:
            raise ErreurRelec("ce fichier n'est pas un paquet .relec")
        (n,) = struct.unpack("<I", debut[len(MAGIQUE) :])
        if n > 4096:
            raise ErreurRelec("en-tête invalide")
        brut = f.read(n)
    try:
        entete = json.loads(brut.decode("ascii"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ErreurRelec("en-tête invalide") from e
    if not isinstance(entete, dict) or sorted(entete) != sorted(CLES_ENTETE):
        raise ErreurRelec("en-tête invalide")
    if entete["version_format"] != VERSION_FORMAT or entete["kdf"] != KDF:
        raise ErreurRelec("version de format ou KDF non prise en charge")
    return entete, debut + brut


def ouvrir_paquet(chemin: Path, mot_de_passe: str) -> PaquetOuvert:
    chemin = Path(chemin)
    entete, prefixe = lire_entete(chemin)
    sel = base64.b64decode(entete["sel"])
    aes = AESGCM(deriver_cle(mot_de_passe, sel, int(entete["iterations"])))
    taille_attendue = len(prefixe) + entete["n_blocs_chiffres"] * entete["taille_bloc_chiffre"]
    if chemin.stat().st_size != taille_attendue:
        raise ErreurRelec("taille du paquet incohérente avec son en-tête")
    p = PaquetOuvert(chemin, entete, prefixe, {}, aes)
    try:
        clair = _dechiffrer(aes, p.bloc_chiffre(0), prefixe)
    except InvalidTag as e:
        raise MotDePasseIncorrect("mot de passe incorrect, ou paquet modifié") from e
    (n,) = struct.unpack_from("<I", clair, 0)
    p.index = json.loads(clair[4 : 4 + n].decode("ascii"))
    return p
