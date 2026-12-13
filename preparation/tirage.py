"""Tirage des segments, des doublons, des blocs et des ordres de lecture.

CAHIER_DES_CHARGES.md, § 4.2 à 4.4 et § 4.9. Fonctions pures : une même
graine et les mêmes candidats donnent exactement le même tirage.

Vocabulaire :
- *candidat* : événement éligible (appel, clap, pince ou fantôme du pipeline) ;
- *segment* : candidat retenu, extrait une fois (un ``segment_id``) ;
- *présentation* : une apparition d'un segment dans un paquet. Un doublon ou
  une ancre est une seconde présentation du même segment, stockée à part
  (``store_id`` propre).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from preparation.config import Config

LECTEURS = ("L1", "L2")
ALPHABET_ID = "abcdefghijkmnpqrstuvwxyz23456789"  # minuscules : jamais de code patient
LONGUEUR_ID = 10


class ErreurTirage(RuntimeError):
    """Tirage impossible avec ces candidats et ces paramètres."""


def arrondi(x: float) -> int:
    """Arrondi au plus proche, demi vers le haut (pas d'arrondi bancaire)."""
    return int(math.floor(x + 0.5))


def arrondi_systematique(attendus: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Arrondi aléatoire systématique : chaque effectif vaut ⌊a⌋ ou ⌈a⌉ et la
    somme est exactement la somme des attendus (si elle est entière)."""
    attendus = np.asarray(attendus, dtype=float)
    if attendus.size == 0:
        return attendus.astype(int)
    u = rng.random()
    c = np.concatenate([[0.0], np.cumsum(attendus)])
    bornes = np.floor(c + u + 1e-9)
    return np.diff(bornes).astype(int)


def _fenetre(row) -> tuple[float, float]:
    return row.onset_s - 40.0, row.fin_s + 40.0


class Fenetres:
    """Fenêtres affichées [début − 40 s ; fin + 40 s] déjà occupées, par EEG."""

    def __init__(self) -> None:
        self._par_eeg: dict[str, list[tuple[float, float]]] = {}

    def ajouter(self, eeg: str, a: float, b: float) -> None:
        self._par_eeg.setdefault(eeg, []).append((a, b))

    def ajouter_ligne(self, row) -> None:
        self.ajouter(row.eeg, *_fenetre(row))

    def recouvre(self, eeg: str, a: float, b: float) -> bool:
        return any(a < y and x < b for x, y in self._par_eeg.get(eeg, ()))

    def recouvre_ligne(self, row) -> bool:
        return self.recouvre(row.eeg, *_fenetre(row))

    def copie(self) -> Fenetres:
        f = Fenetres()
        f._par_eeg = {k: list(v) for k, v in self._par_eeg.items()}
        return f


# --------------------------------------------------------------------------
# Fantômes appariés (§ 4.2)


@dataclass
class TirageFantomes:
    indices: list[int]  # indices dans la table des candidats
    origine: dict[int, str]  # meme_eeg, meme_patient, autre_eeg
    part_voisin_reference: float
    part_voisin_fantomes: float


def tirer_fantomes(
    candidats: pd.DataFrame,
    reference: pd.DataFrame,
    n_fantomes: int,
    occupees: Fenetres,
    exclus: set[int],
    rng: np.random.Generator,
    tolerance_points: float,
    essais: int = 50,
    reserves: set[int] | None = None,
) -> TirageFantomes:
    """Tire ``n_fantomes`` fantômes répartis par EEG au prorata de ``reference``,
    stratifiés sur ``voisin_affiche``, sans recouvrement des fenêtres occupées.

    ``reserves`` : fantômes à ne prendre qu'en dernier recours (utiles à une phase
    ultérieure) ; la stratification sur ``voisin_affiche`` n'en dépend pas."""
    pool = candidats[(candidats["categorie"] == "fantome") & ~candidats.index.isin(exclus)]
    if n_fantomes == 0:
        return TirageFantomes([], {}, float(reference["voisin_affiche"].mean()), 0.0)
    if n_fantomes > len(pool):
        raise ErreurTirage(
            f"pas assez de fantômes éligibles ({n_fantomes} demandés, {len(pool)} disponibles)"
        )
    p = float(reference["voisin_affiche"].mean())
    poids = reference.groupby("eeg").size()
    pid_de = dict(zip(candidats["eeg"], candidats["pid"], strict=False))
    ctx = _ContexteFantomes(pool, reserves or set(), pid_de)
    meilleur = None
    for _ in range(essais):
        res = _un_tirage_fantomes(ctx, poids, n_fantomes, p, occupees.copie(), rng)
        if res is None:
            continue
        part = float(np.mean([ctx.voisin[i] for i in res[0]]))
        ecart = abs(part - p) * 100
        if meilleur is None or ecart < meilleur[2]:
            meilleur = (res, part, ecart)
        if ecart <= tolerance_points:
            break
    if meilleur is None:
        raise ErreurTirage(
            f"pas assez de fantômes éligibles sans recouvrement ({n_fantomes} demandés)"
        )
    (indices, origine), part, ecart = meilleur
    if ecart > tolerance_points:
        raise ErreurTirage(
            "appariement sur voisin_affiche impossible : "
            f"{100 * part:.1f} % chez les fantômes contre {100 * p:.1f} % "
            f"(tolérance {tolerance_points} points)"
        )
    return TirageFantomes(indices, origine, p, part)


class _ContexteFantomes:
    """Ce qui ne dépend pas de l'essai, précalculé une fois (structures Python)."""

    def __init__(self, pool: pd.DataFrame, reserves: set[int], pid_de: dict) -> None:
        self.pid_de = pid_de
        self.reserves = {i for i in reserves if i in pool.index}
        self.ligne = {
            int(i): _Ligne(e, float(o), float(f))
            for i, e, o, f in zip(pool.index, pool["eeg"], pool["onset_s"], pool["fin_s"],
                                  strict=True)
        }  # fmt: skip
        self.voisin = {
            int(i): bool(v) for i, v in zip(pool.index, pool["voisin_affiche"], strict=True)
        }
        self.par_eeg: dict[str, list[int]] = {}
        for i, e in zip(pool.index, pool["eeg"], strict=True):
            self.par_eeg.setdefault(e, []).append(int(i))
        # Fantômes rares (réservés, voisins) : on évite de bloquer leurs fenêtres.
        fen_reserves, fen_voisins = Fenetres(), Fenetres()
        for i in self.reserves:
            fen_reserves.ajouter_ligne(self.ligne[i])
        for i, v in self.voisin.items():
            if v:
                fen_voisins.ajouter_ligne(self.ligne[i])
        self.gene_reserve = {i: fen_reserves.recouvre_ligne(lg) for i, lg in self.ligne.items()}
        self.gene_voisin = {i: fen_voisins.recouvre_ligne(lg) for i, lg in self.ligne.items()}
        self.eegs = sorted(self.par_eeg)


def _un_tirage_fantomes(ctx: _ContexteFantomes, poids, n_fantomes, p, occupees, rng):
    eegs = list(poids.index)
    rng.shuffle(eegs)
    attendus = np.array([poids[e] for e in eegs], dtype=float)
    quotas = arrondi_systematique(attendus * n_fantomes / attendus.sum(), rng)
    quotas_v = arrondi_systematique(quotas * p, rng)  # dont avec voisin_affiche
    choisis: list[int] = []
    origine: dict[int, str] = {}
    deficits: list[tuple[str, bool]] = []

    def prendre(eeg: str, voisin: bool | None, avec_reserve: bool) -> int | None:
        ok = [
            i
            for i in ctx.par_eeg.get(eeg, ())
            if i not in origine
            and (avec_reserve or i not in ctx.reserves)
            and (voisin is None or ctx.voisin[i] == voisin)
            and not occupees.recouvre_ligne(ctx.ligne[i])
        ]
        if not ok:
            return None
        hors_reserve = [i for i in ok if i not in ctx.reserves]
        sans_gene = [i for i in hors_reserve if not ctx.gene_reserve[i]]
        if voisin is False:
            sans_gene = [i for i in sans_gene if not ctx.gene_voisin[i]]
        i = int(rng.choice(sans_gene or hors_reserve or ok))
        occupees.ajouter_ligne(ctx.ligne[i])
        return i

    for eeg, q, qv in zip(eegs, quotas, quotas_v, strict=True):
        demandes = [True] * int(qv) + [False] * int(q - qv)
        rng.shuffle(demandes)
        for v in demandes:
            i = prendre(eeg, v, avec_reserve=False)
            if i is None:
                deficits.append((eeg, v))
            else:
                choisis.append(i)
                origine[i] = "meme_eeg"

    # Déficits : la strate voisin_affiche d'abord (c'est elle qui est appariée),
    # puis la proximité (même EEG, même patient, autre EEG), la réserve en dernier.
    for eeg, v in deficits:
        pid = ctx.pid_de.get(eeg)
        meme_patient = [e for e in ctx.eegs if e != eeg and ctx.pid_de.get(e) == pid]
        autres = [e for e in ctx.eegs if e != eeg and ctx.pid_de.get(e) != pid]
        rng.shuffle(meme_patient)
        rng.shuffle(autres)
        groupes = (([eeg], "meme_eeg"), (meme_patient, "meme_patient"), (autres, "autre_eeg"))
        trouve = _premier(prendre, groupes, v)
        if trouve is None:
            return None
        choisis.append(trouve[0])
        origine[trouve[0]] = trouve[1]
    return choisis, origine


def _premier(prendre, groupes, v: bool):
    for strate in (v, None):
        for avec_reserve in (False, True):
            for groupe, nom in groupes:
                for e in groupe:
                    i = prendre(e, strate, avec_reserve)
                    if i is not None:
                        return i, nom
    return None


@dataclass
class _Ligne:
    eeg: str
    onset_s: float
    fin_s: float


def _ligne(s: pd.Series) -> _Ligne:
    return _Ligne(s["eeg"], float(s["onset_s"]), float(s["fin_s"]))


# --------------------------------------------------------------------------
# Sélections stratifiées


def tirer_stratifie(
    strates: pd.Series,
    n: int,
    rng: np.random.Generator,
    ordre: list | None = None,
    poids: pd.Series | None = None,
) -> list:
    """Tire ``n`` éléments (index de ``strates``) avec allocation proportionnelle.

    ``poids`` (facultatif) : probabilités relatives de tirage dans chaque strate."""
    if n == 0:
        return []
    if n > len(strates):
        raise ErreurTirage("plus de doublons demandés que de segments disponibles")
    groupes = {k: list(g.index) for k, g in strates.groupby(strates, sort=True)}
    cles = ordre or sorted(groupes)
    cles = [k for k in cles if k in groupes]
    tailles = np.array([len(groupes[k]) for k in cles], dtype=float)
    alloc = arrondi_systematique(tailles * n / tailles.sum(), rng)
    choisis = []
    for k, a in zip(cles, alloc, strict=True):
        p = None
        if poids is not None:
            w = poids.loc[groupes[k]].to_numpy(float)
            if (w > 0).sum() >= a:
                p = w / w.sum()
        choisis.extend(rng.choice(groupes[k], size=int(a), replace=False, p=p).tolist())
    return choisis


def _poids_equilibre(indices: list[int], eegs_de: dict[int, str], comptes: dict[str, int]):
    """Préférence pour les EEG peu représentés : poids 1 / (1 + n)²."""
    return pd.Series({k: 1.0 / (1.0 + comptes.get(eegs_de[k], 0)) ** 2 for k in indices})


def tertiles(q: pd.Series, rng: np.random.Generator) -> pd.Series:
    """Tertile (1, 2, 3) de q par rang, ex aequo départagés au hasard ; 0 si q inconnu."""
    out = pd.Series(0, index=q.index, dtype=int)
    connus = q.dropna()
    n = len(connus)
    if n == 0:
        return out
    ordre = np.lexsort((rng.random(n), connus.to_numpy()))
    rangs = np.empty(n, dtype=int)
    rangs[ordre] = np.arange(n)
    out.loc[connus.index] = (3 * rangs // n) + 1
    return out


# --------------------------------------------------------------------------
# Blocs (§ 4.4)


def arrondi_controle(
    cibles: np.ndarray, lignes: np.ndarray, colonnes: np.ndarray, rng: np.random.Generator
) -> np.ndarray:
    """Arrondi contrôlé d'une matrice dont les marges ``lignes`` et ``colonnes``
    sont entières : chaque case vaut ⌊c⌋ ou ⌈c⌉ et les marges sont respectées.
    Résolu comme un flot maximal (chemins augmentants) sur les parties fractionnaires."""
    base = np.floor(cibles + 1e-9).astype(int)
    frac = cibles - base
    offre = lignes - base.sum(axis=1)
    demande = colonnes - base.sum(axis=0)
    n_l, n_c = cibles.shape
    aretes = {(i, j) for i in range(n_l) for j in range(n_c) if frac[i, j] > 1e-9}
    flot = np.zeros_like(base)
    reste_o, reste_d = offre.copy(), demande.copy()

    def chemin() -> list | None:
        # Parcours en largeur dans le graphe résiduel : source → ligne → colonne → puits.
        depart = [i for i in rng.permutation(n_l) if reste_o[i] > 0]
        parent: dict = {("l", i): None for i in depart}
        file = [("l", i) for i in depart]
        while file:
            noeud = file.pop(0)
            if noeud[0] == "l":
                i = noeud[1]
                for j in rng.permutation(n_c):
                    if (i, j) in aretes and flot[i, j] == 0 and ("c", j) not in parent:
                        parent[("c", j)] = noeud
                        if reste_d[j] > 0:
                            return _remonter(parent, ("c", j))
                        file.append(("c", j))
            else:
                j = noeud[1]
                for i in range(n_l):
                    if flot[i, j] == 1 and ("l", i) not in parent:
                        parent[("l", i)] = noeud
                        file.append(("l", i))
        return None

    while reste_o.sum() > 0:
        ch = chemin()
        if ch is None:
            raise ErreurTirage("répartition des strates entre les blocs impossible")
        reste_o[ch[0][1]] -= 1
        reste_d[ch[-1][1]] -= 1
        for a, b in zip(ch, ch[1:], strict=False):
            if a[0] == "l":
                flot[a[1], b[1]] = 1
            else:
                flot[b[1], a[1]] = 0
    return base + flot


def _remonter(parent: dict, noeud) -> list:
    ch = [noeud]
    while parent[ch[-1]] is not None:
        ch.append(parent[ch[-1]])
    return ch[::-1]


def repartir_en_blocs(
    strates: list[str],
    eegs: list[str],
    paires: list[tuple[int, int]],
    taille_bloc: int,
    ecart_min_blocs: int,
    rng: np.random.Generator,
    ordre_strates: list[str],
) -> np.ndarray:
    """Affecte chaque présentation à un bloc.

    - Arrondi contrôlé : chaque bloc reçoit la part cible de chaque strate à un
      près (|n_kb − n_k·s_b/N| < 1), et des tailles égales à un près.
    - Recherche locale (recuit) par échanges *au sein d'une strate*, ce qui
      conserve la composition des blocs. Elle impose les règles des doublons
      (1re présentation dans la première moitié des blocs, 2de au moins
      ``ecart_min_blocs`` blocs plus tard) et répartit les présentations d'un
      même EEG dans des blocs différents, et si possible non consécutifs.
    """
    n = len(strates)
    n_blocs = math.ceil(n / taille_bloc)
    if paires and n_blocs < ecart_min_blocs + 1:
        raise ErreurTirage(f"trop peu de blocs ({n_blocs}) pour placer les doublons")
    # Tailles de blocs égales à un près, puis effectifs par strate et par bloc :
    # arrondi contrôlé de n_k × s_b / N (chaque case vaut l'arrondi inférieur ou
    # supérieur de sa cible ; tailles et effectifs des strates exacts).
    tailles = np.full(n_blocs, n // n_blocs)
    tailles[rng.permutation(n_blocs)[: n % n_blocs]] += 1
    presentes = [st for st in ordre_strates if st in set(strates)]
    if len(presentes) != len(set(strates)):
        raise ErreurTirage("strate inconnue")
    effectifs = np.array([strates.count(st) for st in presentes])
    comptes_sb = arrondi_controle(np.outer(effectifs, tailles) / n, effectifs, tailles, rng)
    bloc = [0] * n
    for k, st in enumerate(presentes):
        membres = [i for i in range(n) if strates[i] == st]
        rng.shuffle(membres)
        places = [b for b in range(n_blocs) for _ in range(int(comptes_sb[k, b]))]
        for i, b in zip(membres, places, strict=True):
            bloc[i] = b

    codes_eeg = {e: j for j, e in enumerate(sorted(set(eegs)))}
    e_idx = [codes_eeg[e] for e in eegs]
    n_eeg = len(codes_eeg)
    comptes = [[0] * n_eeg for _ in range(n_blocs)]
    for i in range(n):
        comptes[bloc[i]][e_idx[i]] += 1
    partenaire = [-1] * n
    for a, b in paires:
        partenaire[a], partenaire[b] = b, a
    moitie = n_blocs / 2.0

    def viol(bi: int, bj: int) -> int:
        lo, hi = (bi, bj) if bi < bj else (bj, bi)
        return (lo >= moitie) + (hi - lo < ecart_min_blocs)

    def adjacence(e: int, ks: tuple[int, ...]) -> int:
        return sum(1 for k in ks if 0 <= k < n_blocs - 1 and comptes[k][e] and comptes[k + 1][e])

    def delta_eeg(e: int, depuis: int, vers: int) -> tuple[int, int]:
        """(Δ paires dans un même bloc, Δ blocs consécutifs) pour un déplacement."""
        ks = tuple({depuis - 1, depuis, vers - 1, vers})
        avant = adjacence(e, ks)
        d_meme = -(comptes[depuis][e] - 1) + comptes[vers][e]
        comptes[depuis][e] -= 1
        comptes[vers][e] += 1
        apres = adjacence(e, ks)
        comptes[depuis][e] += 1
        comptes[vers][e] -= 1
        return d_meme, apres - avant

    par_strate: dict[str, list[int]] = {}
    for i, st in enumerate(strates):
        par_strate.setdefault(st, []).append(i)
    echangeables = [i for i in range(n) if len(par_strate[strates[i]]) > 1]
    if not echangeables:
        return np.array(bloc)

    # Poids : doublons (règle stricte) ≫ même bloc ≫ blocs consécutifs.
    poids_adj = 2
    n_iter = min(120_000, 800 * n)
    tirages_i = rng.integers(len(echangeables), size=n_iter)
    tirages_j = rng.random(n_iter)
    acceptation = rng.random(n_iter)
    for it in range(n_iter):
        i = echangeables[tirages_i[it]]
        cands = par_strate[strates[i]]
        j = cands[int(tirages_j[it] * len(cands))]
        bi, bj = bloc[i], bloc[j]
        if bi == bj:
            continue
        ei, ej = e_idx[i], e_idx[j]
        d_meme = d_adj = 0
        if ei != ej:
            m1, a1 = delta_eeg(ei, bi, bj)
            comptes[bi][ei] -= 1
            comptes[bj][ei] += 1
            m2, a2 = delta_eeg(ej, bj, bi)
            comptes[bi][ei] += 1
            comptes[bj][ei] -= 1
            d_meme, d_adj = m1 + m2, a1 + a2
        d_dup = 0
        pi, pj = partenaire[i], partenaire[j]
        if pi != j:
            if pi >= 0:
                d_dup += viol(bj, bloc[pi]) - viol(bi, bloc[pi])
            if pj >= 0:
                d_dup += viol(bi, bloc[pj]) - viol(bj, bloc[pj])
        delta = 1000 * d_dup + 4 * d_meme + poids_adj * d_adj
        t = 2.0 * (1.0 - it / n_iter) + 1e-3
        if delta <= 0 or acceptation[it] < math.exp(-delta / t):
            bloc[i], bloc[j] = bj, bi
            comptes[bi][ei] -= 1
            comptes[bj][ei] += 1
            comptes[bj][ej] -= 1
            comptes[bi][ej] += 1
    if any(viol(bloc[a], bloc[b]) for a, b in paires):
        raise ErreurTirage("contraintes des doublons impossibles à satisfaire")
    return np.array(bloc)


def ordonner(
    blocs: list[list[int]],
    eegs: list[str],
    ecart_min: int,
    rng: np.random.Generator,
    relances: int = 400,
    debut: int = 0,
    derniere_initiale: dict[str, int] | None = None,
) -> list[int]:
    """Ordre de lecture : blocs dans l'ordre, ordre aléatoire dans chaque bloc,
    deux présentations d'un même EEG à au moins ``ecart_min`` positions.

    Construction gloutonne aléatoire, position par position, avec un contrôle
    de faisabilité anticipé (condition de Hall sur les présentations restantes
    du bloc) ; relances aléatoires en cas d'impasse.
    """
    presents = [{eegs[i] for i in m} for m in blocs]
    for _ in range(relances):
        sequence = _glouton(
            blocs, eegs, ecart_min, rng, presents, debut, dict(derniere_initiale or {})
        )
        if sequence is not None:
            return sequence
    raise ErreurTirage("ordre de lecture impossible avec l'écart minimal entre EEG")


_LOIN = -(10**9)


def _faisable(restants: list[int], eegs, derniere: dict, debut: int, fin: int, ecart: int) -> bool:
    """Les ``restants`` peuvent-ils occuper les positions [debut ; fin] ?"""
    par_eeg: dict[str, int] = {}
    for i in restants:
        par_eeg[eegs[i]] = par_eeg.get(eegs[i], 0) + 1
    liberations = []
    for e, m in par_eeg.items():
        r = max(debut, derniere.get(e, _LOIN) + ecart)
        liberations.extend(r + j * ecart for j in range(m))
    liberations.sort()
    return all(r <= debut + j and r <= fin for j, r in enumerate(liberations))


def _glouton(blocs, eegs, ecart, rng, presents, debut, derniere) -> list[int] | None:
    sequence: list[int] = []
    for b, membres in enumerate(blocs):
        base = debut + len(sequence)
        fin = base + len(membres) - 1
        restants = list(membres)
        suivant = presents[b + 1] if b + 1 < len(blocs) else set()
        for pos in range(base, fin + 1):
            compte: dict[str, int] = {}
            for i in restants:
                compte[eegs[i]] = compte.get(eegs[i], 0) + 1
            cands = [i for i in restants if pos - derniere.get(eegs[i], _LOIN) >= ecart]
            if not cands:
                return None
            rng.shuffle(cands)
            # D'abord les EEG répétés dans ce bloc, puis ceux du bloc suivant :
            # placés tôt, ils laissent de la place à leur apparition suivante.
            cands.sort(key=lambda i: (-compte[eegs[i]], eegs[i] not in suivant))
            choisi = None
            for i in cands:
                ancien = derniere.get(eegs[i])
                derniere[eegs[i]] = pos
                reste = [j for j in restants if j != i]
                if _faisable(reste, eegs, derniere, pos + 1, fin, ecart):
                    choisi = i
                    break
                if ancien is None:
                    del derniere[eegs[i]]
                else:
                    derniere[eegs[i]] = ancien
            if choisi is None:
                return None
            restants.remove(choisi)
            sequence.append(choisi)
    return sequence


# --------------------------------------------------------------------------
# Identifiants


def identifiants(n: int, rng: np.random.Generator, deja: set[str] | None = None) -> list[str]:
    deja = set(deja or ())
    out: list[str] = []
    lettres = np.array(list(ALPHABET_ID))
    while len(out) < n:
        ident = "".join(rng.choice(lettres, size=LONGUEUR_ID))
        if ident not in deja:
            deja.add(ident)
            out.append(ident)
    return out


# --------------------------------------------------------------------------
# Tirage complet


@dataclass
class Tirage:
    cle: pd.DataFrame  # une ligne par présentation (§ 4.7)
    plans: dict[tuple[str, int], pd.DataFrame]  # (lecteur, phase) → plan
    n_blocs: dict[int, int]
    journal: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


STRATES_P1 = ["fantome", "appel_T1", "appel_T2", "appel_T3", "appel_T0"]
STRATES_P2 = ["fantome", "clap", "pince", "ancre"]


def tirer(candidats: pd.DataFrame, config: Config, graine: int) -> Tirage:
    """Tirage complet des deux phases. ``candidats`` : candidats éligibles."""
    lecture = config.lecture
    tol = float(lecture["tolerance_voisin_affiche_points"])
    ecart_blocs = int(lecture["ecart_min_doublon_blocs"])
    ecart_pos = int(lecture["ecart_min_meme_eeg_positions"])
    flux = np.random.SeedSequence(graine).spawn(8)
    rng_p1, rng_p2, rng_d1, rng_d2, rng_ent, rng_blocs, rng_ordre, rng_ids = (
        np.random.default_rng(s) for s in flux
    )
    c = candidats.reset_index(drop=True)
    journal: list[str] = []
    stats: dict = {}

    # ---- Phase 1 : tous les appels éligibles + fantômes appariés
    appels = c[c["categorie"] == "appel"]
    if appels.empty:
        raise ErreurTirage("aucun appel éligible")
    occupees = Fenetres()
    for row in appels.itertuples():
        occupees.ajouter_ligne(row)
    n_f1 = arrondi(config.phase1.ratio_fantomes * len(appels))
    # Fantômes utiles à la phase 2 (sans recouvrement d'un clap ou d'une pince
    # éligible) : la phase 1 ne les prend qu'en dernier recours.
    occ_p2 = occupees.copie()
    for row in c[c["categorie"].isin(config.phase2.types)].itertuples():
        occ_p2.ajouter_ligne(row)
    reserves = {
        i
        for i, row in zip(c.index, c.itertuples(), strict=True)
        if row.categorie == "fantome" and not occ_p2.recouvre_ligne(row)
    }
    f1 = tirer_fantomes(c, appels, n_f1, occupees, set(), rng_p1, tol, reserves=reserves)
    for i in f1.indices:
        occupees.ajouter_ligne(c.loc[i].pipe(_ligne))
    stats["phase1"] = {
        "n_appels": len(appels),
        "n_fantomes": len(f1.indices),
        "voisin_affiche_appels": f1.part_voisin_reference,
        "voisin_affiche_fantomes": f1.part_voisin_fantomes,
    }
    tert = tertiles(appels["q_IR"], rng_p1)
    if (tert == 0).any():
        journal.append(f"phase 1 : {int((tert == 0).sum())} appel(s) sans q_IR (strate T0)")

    segs: list[dict] = []  # segments uniques

    def nouveau_segment(i: int, phase: int, strate: str, **extra) -> int:
        segs.append({"cid": i, "phase": phase, "strate": strate, **extra})
        return len(segs) - 1

    p1_segs = [nouveau_segment(i, 1, f"appel_T{tert[i]}") for i in appels.index]
    p1_segs += [nouveau_segment(i, 1, "fantome", origine_fantome=f1.origine[i]) for i in f1.indices]

    # ---- Phase 2 : claps et pinces, puis fantômes appariés
    p2_stims: list[int] = []
    occ2 = occupees.copie()
    recouvre_p1: dict[int, bool] = {}
    for t in config.phase2.types:
        elig = c[c["categorie"] == t]
        if config.phase2.n_par_patient == 1:
            groupes = [
                (pid, sorted(g["eeg"].unique())) for pid, g in elig.groupby("pid", sort=True)
            ]
        else:
            groupes = [(eeg, [eeg]) for eeg in sorted(elig["eeg"].unique())]
        for _, eegs_g in groupes:
            eeg = eegs_g[int(rng_p2.integers(len(eegs_g)))]
            g = elig[elig["eeg"] == eeg]
            libres = [i for i, row in zip(g.index, g.itertuples(), strict=True)
                      if not occ2.recouvre_ligne(row)]  # fmt: skip
            pool = libres or list(g.index)
            i = int(rng_p2.choice(pool))
            recouvre_p1[i] = not libres
            if not libres:
                journal.append(f"phase 2 ({t}) : fenêtre qui recouvre celle d'un segment retenu")
            occ2.ajouter_ligne(c.loc[i].pipe(_ligne))
            p2_stims.append(i)
    ref2 = c.loc[p2_stims]
    n_f2 = arrondi(config.phase2.ratio_fantomes * len(p2_stims)) if p2_stims else 0
    f2 = tirer_fantomes(c, ref2, n_f2, occ2, set(f1.indices), rng_p2, tol)
    for i in f2.indices:
        occ2.ajouter_ligne(c.loc[i].pipe(_ligne))
    stats["phase2"] = {
        **{f"n_{t}": int((c.loc[p2_stims, "categorie"] == t).sum()) for t in ("clap", "pince")},
        "n_fantomes": len(f2.indices),
        "voisin_affiche_stimulations": f2.part_voisin_reference,
        "voisin_affiche_fantomes": f2.part_voisin_fantomes,
    }
    p2_segs = [nouveau_segment(i, 2, c.loc[i, "categorie"]) for i in p2_stims]
    p2_segs += [nouveau_segment(i, 2, "fantome", origine_fantome=f2.origine[i]) for i in f2.indices]
    for origine_list, phase in ((f1.origine, 1), (f2.origine, 2)):
        n_repli = sum(v != "meme_eeg" for v in origine_list.values())
        if n_repli:
            journal.append(f"phase {phase} : {n_repli} fantôme(s) pris dans un autre EEG")

    # ---- Entraînement : hors étude, sans recouvrement des segments d'étude
    retenus = {segs[s]["cid"] for s in p1_segs + p2_segs}
    ent_segs: list[int] = []
    if config.n_entrainement:
        occ_ent = occ2.copie()
        pools = {
            t: [i for i in c.index[c["categorie"] == t] if i not in retenus]
            for t in ("clap", "pince", "fantome")
        }
        cycle = list(pools)
        rng_ent.shuffle(cycle)
        k = 0
        echecs = 0
        while len(ent_segs) < config.n_entrainement and echecs < len(cycle):
            t = cycle[k % len(cycle)]
            k += 1
            libres = [i for i in pools[t] if not occ_ent.recouvre_ligne(c.loc[i].pipe(_ligne))]
            if not libres:
                echecs += 1
                continue
            # Des EEG différents si possible : l'entraînement est court, et deux
            # segments d'un même EEG y seraient à moins de 5 positions.
            deja = {c.loc[segs[k]["cid"], "eeg"] for k in ent_segs}
            libres = [i for i in libres if c.loc[i, "eeg"] not in deja] or libres
            echecs = 0
            i = int(rng_ent.choice(libres))
            pools[t].remove(i)
            occ_ent.ajouter_ligne(c.loc[i].pipe(_ligne))
            ent_segs.append(nouveau_segment(i, 1, "entrainement", type_entrainement=t))
        if len(ent_segs) < config.n_entrainement:
            raise ErreurTirage("pas assez de segments hors étude pour l'entraînement")

    # ---- Présentations, doublons et ancres
    pres: list[dict] = []

    def presenter(seg: int, phase: int, strate: str, **extra) -> int:
        pres.append({"seg": seg, "phase": phase, "strate": strate, **extra})
        return len(pres) - 1

    def eeg_de(k: int) -> str:
        return c.loc[segs[pres[k]["seg"]]["cid"], "eeg"]

    def comptes(phase: int) -> dict[str, int]:
        out: dict[str, int] = {}
        for k, p in enumerate(pres):
            if p["phase"] == phase:
                out[eeg_de(k)] = out.get(eeg_de(k), 0) + 1
        return out

    p1_pres = [presenter(s, 1, segs[s]["strate"]) for s in p1_segs]
    n_d1 = arrondi(config.phase1.part_doublons * len(p1_segs))
    strates1 = pd.Series({k: pres[k]["strate"] for k in p1_pres})
    eegs_pres = {k: eeg_de(k) for k in p1_pres}
    poids1 = _poids_equilibre(p1_pres, eegs_pres, comptes(1))
    paires1 = []
    for k in tirer_stratifie(strates1, n_d1, rng_d1, STRATES_P1, poids1):
        k2 = presenter(pres[k]["seg"], 1, pres[k]["strate"], doublon_de=k)
        paires1.append((k, k2))

    p2_pres = [presenter(s, 2, segs[s]["strate"]) for s in p2_segs]
    n_d2 = arrondi(config.phase2.part_doublons * len(p2_segs))
    n_anc = arrondi(config.phase2.part_ancres_phase1 * n_d2)
    strates2 = pd.Series({k: pres[k]["strate"] for k in p2_pres})
    eegs_pres.update({k: eeg_de(k) for k in p2_pres})
    poids2 = _poids_equilibre(p2_pres, eegs_pres, comptes(2))
    paires2 = []
    for k in tirer_stratifie(strates2, n_d2 - n_anc, rng_d2, STRATES_P2, poids2):
        k2 = presenter(pres[k]["seg"], 2, pres[k]["strate"], doublon_de=k)
        paires2.append((k, k2))
    deja_doublons = {a for a, _ in paires1}
    sources = [k for k in p1_pres if k not in deja_doublons]
    sources_anc = pd.Series({k: pres[k]["strate"] for k in sources})
    poids_anc = _poids_equilibre(sources, eegs_pres, comptes(2))
    for k in tirer_stratifie(sources_anc, n_anc, rng_d2, STRATES_P1, poids_anc):
        presenter(pres[k]["seg"], 2, "ancre", doublon_de=k, ancre=True)
    ent_pres = [presenter(s, 1, "entrainement", entrainement=True) for s in ent_segs]

    # ---- Blocs et ordres
    plans: dict[tuple[str, int], pd.DataFrame] = {}
    n_blocs: dict[int, int] = {}
    rangs: dict[str, dict[int, int]] = {r: {} for r in LECTEURS}
    for phase, paires, ordre_strates in ((1, paires1, STRATES_P1), (2, paires2, STRATES_P2)):
        etude = [k for k, p in enumerate(pres) if p["phase"] == phase and not p.get("entrainement")]
        if not etude:
            continue
        loc = {k: j for j, k in enumerate(etude)}
        eegs_e = [c.loc[segs[pres[k]["seg"]]["cid"], "eeg"] for k in etude]
        strates_e = [pres[k]["strate"] for k in etude]
        paires_loc = [(loc[a], loc[b]) for a, b in paires]
        ent = [k for k in ent_pres if pres[k]["phase"] == phase]
        n_max = max(pd.Series(eegs_e).value_counts())
        if (n_max - 1) * ecart_pos + 1 > len(etude):
            raise ErreurTirage(
                f"phase {phase} : un EEG a {n_max} présentations sur {len(etude)}, "
                f"trop pour un écart minimal de {ecart_pos} positions"
            )
        for tentative in range(20):
            blocs = repartir_en_blocs(
                strates_e,
                eegs_e,
                paires_loc,
                config.taille_bloc,
                ecart_blocs,
                rng_blocs,
                ordre_strates,
            )
            try:
                ordres = {}
                nb = int(blocs.max()) + 1
                groupes = [[j for j in range(len(etude)) if blocs[j] == b] for b in range(nb)]
                eegs_ent = [c.loc[segs[pres[k]["seg"]]["cid"], "eeg"] for k in ent]
                for lecteur in LECTEURS:
                    # Entraînement d'abord, dans un ordre aléatoire : l'écart minimal
                    # vaut entre l'entraînement et l'étude, pas entre deux segments
                    # d'entraînement (hors étude, parfois d'un même EEG).
                    perm = [int(j) for j in rng_ordre.permutation(len(ent))]
                    derniere = {eegs_ent[j]: pos for pos, j in enumerate(perm)}
                    etude_ordre = ordonner(
                        groupes,
                        eegs_e,
                        ecart_pos,
                        rng_ordre,
                        debut=len(ent),
                        derniere_initiale=derniere,
                    )
                    ordres[lecteur] = [len(etude) + j for j in perm] + etude_ordre
                break
            except ErreurTirage:
                if tentative == 19:
                    raise
        n_blocs[phase] = int(blocs.max()) + 1
        for j, k in enumerate(etude):
            pres[k]["bloc"] = int(blocs[j]) + 1
        for k in ent:
            pres[k]["bloc"] = 0
        for lecteur in LECTEURS:
            for rang, j in enumerate(ordres[lecteur], start=1):
                k = etude[j] if j < len(etude) else ent[j - len(etude)]
                rangs[lecteur][k] = rang
        # La 1re présentation d'une paire est celle du bloc le plus précoce.
        for a, b in paires:
            if pres[a]["bloc"] > pres[b]["bloc"]:
                pres[a]["doublon_de"], pres[b]["doublon_de"] = b, None

    # ---- Identifiants et clé
    ids = identifiants(2 * len(pres) + len(segs), rng_ids)
    pres_ids = ids[: len(pres)]
    store_ids = ids[len(pres) : 2 * len(pres)]
    seg_ids = ids[2 * len(pres) :]
    # Chaque segment unique a une seule 1re présentation : celle sans « doublon_de ».
    lignes = []
    for k, p in enumerate(pres):
        s = segs[p["seg"]]
        row = c.loc[s["cid"]]
        categorie = "entrainement" if p.get("entrainement") else row["categorie"]
        cible = p.get("doublon_de")
        lignes.append(
            {
                "presentation_id": pres_ids[k],
                "store_id": store_ids[k],
                "segment_id": seg_ids[p["seg"]],
                "phase": p["phase"],
                "bloc": p["bloc"],
                "rang_L1": rangs["L1"][k],
                "rang_L2": rangs["L2"][k],
                "categorie": categorie,
                "doublon_de": pres_ids[cible] if cible is not None else "",
                "ancre_phase1": bool(p.get("ancre", False)),
                "eeg": row["eeg"],
                "pid": row["pid"],
                "onset_s": row["onset_s"],
                "fin_s": row["fin_s"],
                "duree_stim_s": row["duree_stim_s"],
                "q_IR": row["q_IR"],
                "tertile_q": int(s["strate"][-1]) if s["strate"].startswith("appel_T") else 0,
                "voisin_s": row["voisin_s"],
                "voisin_affiche": bool(row["voisin_affiche"]),
                "recouvrement": False,
                "origine_fantome": s.get("origine_fantome", ""),
                "type_entrainement": s.get("type_entrainement", ""),
            }
        )
    cle = pd.DataFrame(lignes)
    cle["recouvrement"] = _recouvrements(cle)
    cle = cle.sort_values(["phase", "rang_L1"]).reset_index(drop=True)

    for phase in (1, 2):
        sous = cle[cle["phase"] == phase]
        for lecteur in LECTEURS:
            plans[(lecteur, phase)] = (
                pd.DataFrame(
                    {
                        "rang": sous[f"rang_{lecteur}"],
                        "bloc": sous["bloc"],
                        "presentation_id": sous["presentation_id"],
                        "store_id": sous["store_id"],
                        "entrainement": sous["categorie"] == "entrainement",
                    }
                )
                .sort_values("rang")
                .reset_index(drop=True)
            )
    return Tirage(cle=cle, plans=plans, n_blocs=n_blocs, journal=journal, stats=stats)


def _recouvrements(cle: pd.DataFrame) -> list[bool]:
    """Vrai si la fenêtre affichée recouvre celle d'un autre segment d'étude."""
    etude = cle[cle["categorie"] != "entrainement"].drop_duplicates("segment_id")
    par_eeg = {e: g for e, g in etude.groupby("eeg")}
    out = []
    for row in cle.itertuples():
        g = par_eeg.get(row.eeg)
        a, b = row.onset_s - 40.0, row.fin_s + 40.0
        if g is None:
            out.append(False)
            continue
        autres = g[g["segment_id"] != row.segment_id]
        out.append(bool(((autres["onset_s"] - 40.0 < b) & (a < autres["fin_s"] + 40.0)).any()))
    return out


# --------------------------------------------------------------------------
# Contrôles automatiques (§ 4.9, partie tirage)


def controler(t: Tirage, config: Config, candidats: pd.DataFrame) -> list[str]:
    """Renvoie la liste des écarts aux règles ; vide si tout est conforme."""
    lecture = config.lecture
    erreurs: list[str] = []
    cle = t.cle
    motif_id = re.compile(f"[{ALPHABET_ID}]{{{LONGUEUR_ID}}}")
    for col in ("presentation_id", "store_id", "segment_id"):
        if not cle[col].map(lambda v: bool(motif_id.fullmatch(v))).all():
            erreurs.append(f"{col} : format inattendu")
    if cle["presentation_id"].duplicated().any() or cle["store_id"].duplicated().any():
        erreurs.append("identifiant de présentation ou de stockage présenté deux fois")
    tous = pd.concat([cle["presentation_id"], cle["store_id"]])
    if tous.duplicated().any() or set(tous) & set(cle["segment_id"]):
        erreurs.append("identifiants non distincts")

    # Effectifs
    etude = cle[cle["categorie"] != "entrainement"]
    uniques = etude[etude["doublon_de"] == ""]
    p1 = uniques[uniques["phase"] == 1]
    n_appels_elig = int((candidats["categorie"] == "appel").sum())
    if (p1["categorie"] == "appel").sum() != n_appels_elig:
        erreurs.append("phase 1 : tous les appels éligibles ne sont pas retenus")
    n_f1 = arrondi(config.phase1.ratio_fantomes * n_appels_elig)
    if (p1["categorie"] == "fantome").sum() != n_f1:
        erreurs.append("phase 1 : nombre de fantômes non conforme")
    if (etude["phase"] == 1).sum() - len(p1) != arrondi(config.phase1.part_doublons * len(p1)):
        erreurs.append("phase 1 : nombre de doublons non conforme")
    p2 = uniques[uniques["phase"] == 2]
    n_stim2 = int(p2["categorie"].isin(["clap", "pince"]).sum())
    if (p2["categorie"] == "fantome").sum() != arrondi(config.phase2.ratio_fantomes * n_stim2):
        erreurs.append("phase 2 : nombre de fantômes non conforme")
    n_d2 = arrondi(config.phase2.part_doublons * len(p2))
    if (etude["phase"] == 2).sum() - len(p2) != n_d2:
        erreurs.append("phase 2 : nombre de doublons non conforme")
    if etude["ancre_phase1"].sum() != arrondi(config.phase2.part_ancres_phase1 * n_d2):
        erreurs.append("phase 2 : nombre d'ancres non conforme")
    if (cle["categorie"] == "entrainement").sum() != config.n_entrainement:
        erreurs.append("entraînement : effectif non conforme")
    if p1["segment_id"].duplicated().any() or p2["segment_id"].duplicated().any():
        erreurs.append("un segment unique est présenté deux fois comme 1re présentation")
    if set(p1["segment_id"]) & set(p2["segment_id"]):
        erreurs.append("un segment de phase 1 est retiré en phase 2")

    # Doublons et ancres
    par_id = cle.set_index("presentation_id")
    for phase in (1, 2):
        nb = t.n_blocs.get(phase, 0)
        doubl = etude[(etude["phase"] == phase) & (etude["doublon_de"] != "")]
        for row in doubl.itertuples():
            if row.doublon_de not in par_id.index:
                erreurs.append("doublon : source introuvable")
                continue
            src = par_id.loc[row.doublon_de]
            if isinstance(src, pd.DataFrame):
                erreurs.append("doublon : source ambiguë")
                continue
            if src["segment_id"] != row.segment_id:
                erreurs.append("doublon : segment différent de sa source")
            if row.ancre_phase1:
                if src["phase"] != 1:
                    erreurs.append("ancre : la source n'est pas en phase 1")
                continue
            if src["bloc"] >= nb / 2.0 + 1:  # blocs numérotés à partir de 1
                erreurs.append("doublon : 1re présentation hors de la première moitié des blocs")
            if row.bloc - src["bloc"] < lecture["ecart_min_doublon_blocs"]:
                erreurs.append("doublon : moins de 3 blocs d'écart")

    # Lecteurs : mêmes blocs, écart entre segments d'un même EEG
    ecart = lecture["ecart_min_meme_eeg_positions"]
    for phase in (1, 2):
        sous = cle[cle["phase"] == phase]
        for lecteur in LECTEURS:
            seq = sous.sort_values(f"rang_{lecteur}")
            if list(seq[f"rang_{lecteur}"]) != list(range(1, len(seq) + 1)):
                erreurs.append(f"{lecteur} phase {phase} : rangs non contigus")
            if list(seq["bloc"]) != sorted(seq["bloc"]):
                erreurs.append(f"{lecteur} phase {phase} : blocs hors d'ordre")
            ent = seq["categorie"] == "entrainement"
            if ent.any() and not ent.iloc[: int(ent.sum())].all():
                erreurs.append(f"{lecteur} : l'entraînement n'est pas au début")
            dernier: dict[str, int] = {}
            for rang, eeg, cat in zip(
                seq[f"rang_{lecteur}"], seq["eeg"], seq["categorie"], strict=True
            ):
                if cat != "entrainement" and eeg in dernier and rang - dernier[eeg] < ecart:
                    erreurs.append(f"{lecteur} phase {phase} : même EEG à moins de {ecart} rangs")
                    break
                dernier[eeg] = rang

    # Composition des blocs
    for phase, cats in ((1, ["fantome"]), (2, ["fantome", "clap", "pince"])):
        sous = etude[etude["phase"] == phase]
        if sous.empty:
            continue
        tailles = sous.groupby("bloc").size()
        if tailles.max() > config.taille_bloc or tailles.max() - tailles.min() > 1:
            erreurs.append(f"phase {phase} : tailles de blocs non conformes")
        strate = sous["categorie"].where(~sous["ancre_phase1"], "ancre")
        for cat in cats:
            part = (strate == cat).mean()
            n_b = (strate == cat).groupby(sous["bloc"]).sum()
            if ((n_b - part * tailles).abs() > 1.0 + 1e-9).any():
                erreurs.append(f"phase {phase} : part de « {cat} » non conforme dans un bloc")
        if phase == 1:
            t = sous["tertile_q"].where(sous["categorie"] == "appel", -1)
            for k in (1, 2, 3):
                part = (t == k).mean()
                n_b = (t == k).groupby(sous["bloc"]).sum()
                if ((n_b - part * tailles).abs() > 1.0 + 1e-9).any():
                    erreurs.append(f"phase 1 : tertile {k} mal réparti entre les blocs")

    # Appariement sur voisin_affiche
    tol = lecture["tolerance_voisin_affiche_points"]
    for phase, ref in ((1, ["appel"]), (2, ["clap", "pince"])):
        u = uniques[uniques["phase"] == phase]
        vrais = u[u["categorie"].isin(ref)]
        faux = u[u["categorie"] == "fantome"]
        if len(vrais) and len(faux):
            ecart_pts = 100 * abs(vrais["voisin_affiche"].mean() - faux["voisin_affiche"].mean())
            if ecart_pts > tol + 1e-9:
                erreurs.append(f"phase {phase} : écart de voisin_affiche de {ecart_pts:.1f} points")

    # Fantômes : sans recouvrement des segments retenus avant eux (phase 1 :
    # segments de phase 1 ; phase 2 : segments des deux phases).
    for phase, avant in ((1, (1,)), (2, (1, 2))):
        fant = uniques[(uniques["phase"] == phase) & (uniques["categorie"] == "fantome")]
        autres = uniques[uniques["phase"].isin(avant)]
        for f in fant.itertuples():
            g = autres[(autres["eeg"] == f.eeg) & (autres["segment_id"] != f.segment_id)]
            if (
                (g["onset_s"] - 40.0 < f.fin_s + 40.0) & (f.onset_s - 40.0 < g["fin_s"] + 40.0)
            ).any():
                erreurs.append(
                    f"phase {phase} : un fantôme recouvre la fenêtre d'un segment retenu"
                )
                break
    # Entraînement : sans recouvrement des segments d'étude
    for e in cle[cle["categorie"] == "entrainement"].itertuples():
        g = uniques[uniques["eeg"] == e.eeg]
        if ((g["onset_s"] - 40.0 < e.fin_s + 40.0) & (e.onset_s - 40.0 < g["fin_s"] + 40.0)).any():
            erreurs.append("un segment d'entraînement recouvre un segment d'étude")
            break
    return sorted(set(erreurs))
