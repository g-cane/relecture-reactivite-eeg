"""Format .relec (§ 5) : chiffrement, AAD, taille constante, mots de passe.

Signaux synthétiques aléatoires, générés à la volée.
"""

from __future__ import annotations

import base64
import json
import re
import struct
from pathlib import Path

import numpy as np
import pytest

from preparation import relec

N_TOTAL = 600
MDP = "ABCD-EFGH-JKLM-NPQR"


def _segments(n: int, graine: int = 0) -> dict[str, relec.SegmentClair]:
    rng = np.random.default_rng(graine)
    sortie = {}
    for k in range(n):
        sid = f"seg{k:03d}x" + "abcdefghij"[k % 10] * 3  # identifiant arbitraire de test
        n_utile = int(rng.integers(N_TOTAL // 2, N_TOTAL + 1))
        d = np.zeros((relec.N_VOIES, N_TOTAL), dtype=np.int16)
        ecg = bool(k % 2)
        d[: 8 + ecg, :n_utile] = rng.integers(-30000, 30000, (8 + ecg, n_utile))
        sortie[sid] = relec.SegmentClair(
            store_id=sid,
            donnees=d,
            echelles_uV=[0.1] * 8 + [0.5 if ecg else 1.0],
            ecg_present=ecg,
            i_t0=int(rng.integers(0, n_utile)),
            n_utile=n_utile,
        )
    return sortie


def _ecrire(chemin: Path, segs: dict, iterations: int = relec.ITERATIONS, mdp: str = MDP):
    plan = [
        {"rang": i + 1, "bloc": i // 2 + 1, "presentation_id": f"p{i:09d}", "store_id": sid,
         "entrainement": i == 0}
        for i, sid in enumerate(segs)
    ]  # fmt: skip
    return relec.ecrire_paquet(
        chemin,
        mdp,
        lecteur="L1",
        phase=1,
        version_app_attendue="0.1.0",
        plan=plan,
        config_lecture={"fs_cible_Hz": 256},
        n_total=N_TOTAL,
        store_ids=list(segs),
        segment=segs.__getitem__,
        iterations=iterations,
    ), plan


@pytest.fixture(scope="module")
def paquet(tmp_path_factory):
    segs = _segments(5)
    chemin = tmp_path_factory.mktemp("relec") / "paquet.relec"
    resume, plan = _ecrire(chemin, segs)
    return {"chemin": chemin, "segs": segs, "plan": plan, "resume": resume}


# --------------------------------------------------------------------------
# Mots de passe


def test_mot_de_passe_format():
    vus = set()
    for _ in range(200):
        m = relec.generer_mot_de_passe()
        assert re.fullmatch(r"[23456789A-HJ-NP-Z]{4}(-[23456789A-HJ-NP-Z]{4}){3}", m)
        vus.add(m)
    assert len(vus) == 200
    assert len(relec.ALPHABET_MDP) == 32
    assert not set("0O1lI") & set(relec.ALPHABET_MDP)


@pytest.mark.parametrize(
    "saisie",
    ["ABCD-EFGH-JKLM-NPQR", "abcdefghjklmnpqr", " abcd efgh\tjklm–npqr ", "aBcD-eFgH jKlMnPqR"],
)
def test_mot_de_passe_normalise(saisie):
    assert relec.normaliser_mot_de_passe(saisie) == "ABCDEFGHJKLMNPQR"


@pytest.mark.parametrize(
    "saisie", ["ABCD-EFGH-JKLM", "ABCD-EFGH-JKLM-NPQ0", "ABCD-EFGH-JKLM-NPQRS"]
)
def test_mot_de_passe_refuse(saisie):
    with pytest.raises(relec.ErreurRelec):
        relec.normaliser_mot_de_passe(saisie)


# --------------------------------------------------------------------------
# Paquet


def test_aller_retour(paquet):
    p = relec.ouvrir_paquet(paquet["chemin"], "abcd efgh jklm npqr")
    assert p.index["plan"] == paquet["plan"]
    assert (p.index["lecteur"], p.index["phase"]) == ("L1", 1)
    assert sorted(p.index["blocs"].values()) == list(range(1, 6))
    for sid, s in paquet["segs"].items():
        meta, donnees = p.segment(sid)
        np.testing.assert_array_equal(donnees, s.donnees)
        assert meta["n_utile"] == s.n_utile and meta["i_t0"] == s.i_t0
        assert meta["ecg_present"] == s.ecg_present
        assert meta["echelles_uV"] == s.echelles_uV
        assert meta["voies"] == list(relec.VOIES)
        assert sorted(meta) == sorted(relec.CLES_META)


def test_en_tete_en_clair_minimal(paquet):
    entete, prefixe = relec.lire_entete(paquet["chemin"])
    assert prefixe.startswith(b"RELEC1")
    assert sorted(entete) == sorted(relec.CLES_ENTETE)
    assert entete["kdf"] == "PBKDF2-SHA256" and entete["iterations"] == 600_000
    assert len(base64.b64decode(entete["sel"])) == 16
    assert entete["n_blocs_chiffres"] == 6


def test_taille_constante(paquet, tmp_path):
    entete, prefixe = relec.lire_entete(paquet["chemin"])
    t = entete["taille_bloc_chiffre"]
    assert t == relec.taille_bloc_chiffre(N_TOTAL)
    assert paquet["chemin"].stat().st_size == len(prefixe) + 6 * t
    # Un autre paquet, d'autres segments (longueurs utiles différentes) : même taille de bloc.
    r2, _ = _ecrire(tmp_path / "autre.relec", _segments(3, graine=9))
    assert r2.taille_bloc_chiffre == t


def test_ordre_des_blocs_aleatoire(tmp_path):
    segs = _segments(12)
    ordres = set()
    for k in range(3):
        _ecrire(tmp_path / f"p{k}.relec", segs)
        p = relec.ouvrir_paquet(tmp_path / f"p{k}.relec", MDP)
        ordres.add(tuple(p.index["blocs"][sid] for sid in segs))
    assert len(ordres) > 1


def test_mauvais_mot_de_passe(paquet):
    with pytest.raises(relec.MotDePasseIncorrect):
        relec.ouvrir_paquet(paquet["chemin"], "ABCD-EFGH-JKLM-NPQS")


def _copie(paquet, tmp_path) -> tuple[Path, bytearray, dict, int]:
    brut = bytearray(paquet["chemin"].read_bytes())
    entete, prefixe = relec.lire_entete(paquet["chemin"])
    return tmp_path / "copie.relec", brut, entete, len(prefixe)


def test_blocs_intervertis_refuses(paquet, tmp_path):
    chemin, brut, entete, debut = _copie(paquet, tmp_path)
    t = entete["taille_bloc_chiffre"]
    b1 = brut[debut + t : debut + 2 * t]
    brut[debut + t : debut + 2 * t] = brut[debut + 2 * t : debut + 3 * t]
    brut[debut + 2 * t : debut + 3 * t] = b1
    chemin.write_bytes(bytes(brut))
    p = relec.ouvrir_paquet(chemin, MDP)
    inverse = {v: k for k, v in p.index["blocs"].items()}
    for numero in (1, 2):
        with pytest.raises(relec.ErreurRelec, match="falsifié"):
            p.segment(inverse[numero])
    p.segment(inverse[3])  # les autres blocs restent lisibles


def test_bloc_modifie_refuse(paquet, tmp_path):
    chemin, brut, entete, debut = _copie(paquet, tmp_path)
    t = entete["taille_bloc_chiffre"]
    brut[debut + 3 * t + 100] ^= 0x01
    chemin.write_bytes(bytes(brut))
    p = relec.ouvrir_paquet(chemin, MDP)
    inverse = {v: k for k, v in p.index["blocs"].items()}
    with pytest.raises(relec.ErreurRelec):
        p.segment(inverse[3])


def test_bloc_d_un_autre_paquet_refuse(paquet, tmp_path):
    """Même mot de passe, autre paquet : l'identifiant du paquet est dans l'AAD."""
    r2, _ = _ecrire(tmp_path / "autre.relec", paquet["segs"])
    chemin, brut, entete, debut = _copie(paquet, tmp_path)
    autre = (tmp_path / "autre.relec").read_bytes()
    t = entete["taille_bloc_chiffre"]
    brut[debut + t : debut + 2 * t] = autre[debut + t : debut + 2 * t]
    chemin.write_bytes(bytes(brut))
    p = relec.ouvrir_paquet(chemin, MDP)
    inverse = {v: k for k, v in p.index["blocs"].items()}
    with pytest.raises(relec.ErreurRelec):
        p.segment(inverse[1])


def test_en_tete_modifie_refuse(paquet, tmp_path):
    """L'en-tête en clair est l'AAD de l'index : le modifier rend l'index illisible."""
    chemin, brut, entete, debut = _copie(paquet, tmp_path)
    (n,) = struct.unpack_from("<I", brut, 6)
    j = json.loads(brut[10 : 10 + n])
    # Mêmes valeurs, même longueur, autre ordre des clés : seuls les octets changent.
    nouveau = json.dumps(dict(reversed(list(j.items()))), separators=(",", ":")).encode()
    assert len(nouveau) == n and nouveau != bytes(brut[10 : 10 + n])
    brut[10 : 10 + n] = nouveau
    chemin.write_bytes(bytes(brut))
    with pytest.raises(relec.MotDePasseIncorrect):
        relec.ouvrir_paquet(chemin, MDP)


def test_fichier_tronque_refuse(paquet, tmp_path):
    chemin, brut, _, _ = _copie(paquet, tmp_path)
    chemin.write_bytes(bytes(brut[:-1]))
    with pytest.raises(relec.ErreurRelec, match="taille"):
        relec.ouvrir_paquet(chemin, MDP)


def test_pas_un_paquet(tmp_path):
    (tmp_path / "x.relec").write_bytes(b"PK\x03\x04" + bytes(100))
    with pytest.raises(relec.ErreurRelec, match="pas un paquet"):
        relec.ouvrir_paquet(tmp_path / "x.relec", MDP)


def test_rien_en_clair(paquet):
    """Ni identifiant, ni plan, ni signal lisible hors de l'en-tête."""
    brut = paquet["chemin"].read_bytes()
    _, prefixe = relec.lire_entete(paquet["chemin"])
    corps = brut[len(prefixe) :]
    for sid in paquet["segs"]:
        assert sid.encode() not in brut
    # Motifs assez longs pour ne pas apparaître par hasard dans le chiffré.
    for motif in (b'"plan"', b'"lecteur"', b'"store_id"', b'"presentation_id"', b'"L1"'):
        assert motif not in corps


def test_plan_incoherent_refuse(tmp_path):
    segs = _segments(3)
    with pytest.raises(relec.ErreurRelec, match="mêmes store_id"):
        relec.ecrire_paquet(
            tmp_path / "x.relec", MDP, lecteur="L1", phase=1, version_app_attendue="0",
            plan=[], config_lecture={}, n_total=N_TOTAL, store_ids=list(segs),
            segment=segs.__getitem__,
        )  # fmt: skip
