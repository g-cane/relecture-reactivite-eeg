# Application web de relecture à l'aveugle de la réactivité EEG (PRONOSTICLINIC)

Cahier des charges pour Claude Code, **version 4, édition publique, du 13 décembre 2026**. Elle remplace les versions 2, 3 et 3.1. Rédigé par Grégoire avec Claude.

> **Pourquoi une édition publique.** Le dépôt est public et l'URL du site y mène directement. Pour ne pas renseigner les relecteurs avant leur lecture, ce document ne donne **ni les proportions du tirage** (fantômes, doublons, blocs), **ni les effectifs, ni le plan d'analyse**. Ces valeurs sont des **paramètres** lus dans `config_local.yaml`, qui n'est pas versionné. Elles figurent dans le protocole, tenu hors du dépôt, et leur empreinte SHA-256 est committée dans `engagements/` avant la première lecture. Claude Code implémente des paramètres et les teste avec des valeurs arbitraires.

**Ce qui change par rapport à la version 3.1**
- L'application devient une **application web statique**, servie par **GitHub Pages**.
- Les **données ne passent jamais par GitHub** : elles circulent dans des paquets chiffrés, par un canal du CHU.
- Les réponses sont enregistrées dans le navigateur, dans un journal infalsifiable, puis exportées.
- La **case artefact** revient.

## 0. En bref

- **2 relecteurs** (codes `L1` et `L2`) lisent **les mêmes segments**, chacun de son côté et dans son propre ordre.
- **Un segment** affiché dure 80 s : de 40 s avant à 40 s après le début d'une stimulation. La stimulation est soit vraie, soit fausse (« fantôme » : un instant tiré au hasard dans le même EEG). Le relecteur ignore si elle est vraie et de quel type elle est.
- **Réponse** : réactivité `oui` / `non` / `ininterprétable`. Si `oui`, un ou plusieurs types : accélération du rythme de base, ralentissement, SIRPIDs, autre (texte libre). Une **case artefact** facultative s'y ajoute.
- **Deux phases**. Phase 1 : tous les appels, qui portent le critère principal. Phase 2 : un claquement de mains (« clap ») et une stimulation nociceptive (« pince ») par patient, en analyse exploratoire. Fantômes et doublons sont mêlés aux vrais segments, dans des proportions fixées par des paramètres (`config_local.yaml`). Après chaque phase, les discordances sont relues ensemble en séance de consensus.
- **Architecture**
  - **Côté Grégoire** : sur son PC, et **hors du dépôt git**, un script lit les EDF, fait le tirage et produit un **paquet chiffré par relecteur**. Il écrit aussi la clé secrète.
  - **Côté GitHub** : le dépôt et GitHub Pages ne contiennent que **du code**.
  - **Côté relecteur** : il ouvre le site, charge son paquet (reçu par un canal du CHU) et tape son mot de passe. Tout se passe dans le navigateur.
  - **Retour** : les réponses sont gardées dans le navigateur et exportées en fin de bloc. Les fichiers d'export reviennent à Grégoire.

## 1. Principes non négociables

1. **Aveugle sur deux plans : vrai ou fantôme, et type de stimulation.** Rien ne doit permettre de les deviner : ni annotation, ni heure, ni date, ni nom de fichier, ni position dans l'enregistrement, ni type, ni taille de fichier. Le marqueur affiché à t = 0 est identique pour tous les segments.
2. **Aucune donnée patient sur GitHub, même chiffrée.** Cela vaut pour :
   - le dépôt, historique compris ;
   - le site Pages ;
   - les Actions et leurs artefacts ;
   - les issues, les pull requests, les releases et les wikis.

   Les signaux EEG, les listes d'événements, les sorties du pipeline, la clé du tirage, la graine, les mots de passe et les réponses des lecteurs **ne sont jamais committés**. Les seules données admises dans le dépôt sont **synthétiques**, et elles sont générées au moment des tests, pas committées.
3. **Pseudonymisation.**
   - Les paquets ne contiennent ni code `RC`, `PT` ou `NEU`, ni date, ni en-tête EDF.
   - Les identifiants sont aléatoires.
   - La correspondance est dans `cle_segments.csv`, qui reste sur le PC de Grégoire (§ 4.7).
4. **Chiffrement.**
   - Chaque paquet est chiffré en AES-256-GCM.
   - La clé est dérivée du mot de passe par PBKDF2-HMAC-SHA-256 avec 600 000 itérations et un sel aléatoire de 16 octets.
   - Il y a un mot de passe par relecteur et par phase, transmis par un **autre canal** que le paquet. Il compte 16 caractères tirés d'un alphabet de 32 symboles sans ambiguïté (`23456789ABCDEFGHJKLMNPQRSTUVWXYZ` : ni 0, O, 1, l ni I), affichés en 4 groupes de 4 (`XXXX-XXXX-XXXX-XXXX`).
   - Le déchiffrement se fait dans le navigateur, en mémoire seulement. **Aucun signal en clair n'est jamais stocké** dans le navigateur (ni IndexedDB, ni localStorage, ni cache).
5. **Aucune donnée ne transite par le réseau.**
   - Le site ne télécharge que son propre code ; le paquet est lu localement, par un sélecteur de fichier.
   - Ni CDN, ni police distante, ni statistiques d'usage, ni télémétrie : toutes les dépendances sont incluses dans le build.
   - Une politique de sécurité du contenu (CSP) est posée en balise `<meta>` (§ 6.8).
6. **Reproductibilité et engagement.**
   - La graine du tirage est **secrète** jusqu'à la levée d'aveugle. Elle est rangée dans le dossier secret et publiée ensuite.
   - Les plans sont générés **une fois**, avant toute lecture.
   - Le **protocole** (PDF tenu hors du dépôt) est engagé par son SHA-256 avec `preparation/engager_protocole.py <pdf> --version 1.0`, avant la première lecture. Le script ne copie pas le fichier et refuse un chemin situé dans le dépôt. `engagements/protocole.json` est une liste **en ajout seul** d'entrées `{version, date, nom_fichier, sha256}` : les amendements (1.1, 1.2…) s'ajoutent à la suite, une version déjà engagée est refusée, et aucune entrée n'est modifiée ni supprimée (contrôlé par le script, par le hook de commit et, sur tout l'historique, par la CI).
   - Les **empreintes SHA-256** de la clé, des plans et des paquets des deux phases sont committées dans `engagements/`, en un seul commit, avant la distribution des paquets de phase 1. Elles prouvent, horodatage git à l'appui, que l'allocation était figée, sans rien en révéler.
   - La version de l'application est gelée par un tag.
   - Chaque réponse enregistre la version de l'application et l'empreinte du paquet.
7. **Pas de levée d'aveugle dans l'application.** Elle passe par un script séparé, sur le PC de Grégoire.
8. **Développement sur données synthétiques seulement.**
   - Claude Code travaille **uniquement dans le dépôt**. Il n'a accès ni au dossier des EDF ni aux sorties du pipeline.
   - Les chemins réels sont dans `config_local.yaml`, un fichier non versionné.
   - Grégoire lance lui-même la préparation. Il ne transmet à Claude Code que ce qu'affiche `preparer_segments.py --verifier` : noms de colonnes, effectifs, noms de voies et fréquence d'échantillonnage. Aucune ligne de données.
   - Ne jamais utiliser de fichier `TABLE_CORRESPONDANCE_*`.
   - Les numérotations NEU et RC sont indépendantes : ne jamais déduire l'une de l'autre.

## 2. Architecture

```
PC DE GRÉGOIRE (hors dépôt)            GITHUB (code seulement)        POSTE DU RELECTEUR (navigateur)
EDF + sorties du pipeline
   │
   ▼
preparer_segments.py
construire_paquets.py ─► paquets chiffrés .relec ──(canal CHU)──────────► site Pages : charge le paquet,
   │                     mots de passe ─────────(autre canal)──────────►  déchiffre en mémoire, affiche
   ▼                                                                       IndexedDB : réponses + journal
relecture_secret\ : clé, graine, mots de passe,                             │
cache des signaux, rapport                       dépôt git :                ▼
   ▲                                             code, tests,           export_*.json (fin de bloc)
   │                                             engagements/ (SHA-256)     │
suivi.py, discordances.py, lever_aveugle.py ◄────────(canal CHU)────────────┘
```

| Composant | Où il tourne | Ce qu'il voit |
|---|---|---|
| `preparer_segments.py` | PC de Grégoire | EDF, sorties du pipeline, graine |
| Site web | Navigateur du relecteur, servi par Pages | Son paquet déchiffré (en mémoire) et ses réponses |
| `suivi.py`, `discordances.py` | PC de Grégoire | Exports des relecteurs, cache des signaux ; **pas la clé** |
| `lever_aveugle.py` | PC de Grégoire, à la fin | Exports et clé |

## 3. Données d'entrée (lues seulement par `preparer_segments.py`, sur le PC de Grégoire)

Les chemins sont donnés dans `config_local.yaml`, non versionné :

```yaml
dossier_edf: '<chemin du dossier des EDF>'
racine_pipeline: '<chemin du dossier PRONOSTICLINIC_stimulations>'
dossier_secret: '<chemin du dossier relecture_secret, hors du dépôt>'
# Paramètres du tirage (valeurs du protocole, jamais versionnées) :
phase1: {ratio_fantomes: <r>, part_doublons: <d>}
phase2: {n_par_patient: <1 ou "eeg">, types: [clap, pince], ratio_fantomes: <r>, part_doublons: <d>, part_ancres_phase1: <a>}
taille_bloc: <n>
n_entrainement: <n>
```

Colonnes **attendues**, à confirmer par `preparer_segments.py --verifier` :

| Fichier (relatif à `racine_pipeline`) | Usage |
|---|---|
| `riemann\reactivite_P_rangs_appels_toutes.csv` | Stimulations **analysées** des trois types. Colonnes `eeg, pid, appel, onset_s, feature, q, type`. Une stimulation = un couple distinct (`eeg`, `onset_s`), avec `type` ∈ {`appel`, `clap`, `pince`}. Le score de stratification est `q` de la ligne `feature == "I_R"`, qui va **seulement** dans la clé. Les effectifs attendus sont affichés par `--verifier`. |
| `riemann\reactivite_P_episodes_toutes.csv` | Épisodes et fantômes **analysés**. Colonnes `evenement, eeg, pid, episode, onset_s, type, dt_prec_stim_s, type_prec_stim`. Les fantômes sont les lignes où `evenement == "faux"`. Un épisode (vrai ou fantôme) est retenu par le pipeline s'il figure dans cette table. |
| `epochs\{appel,clap,pince,faux}_10s_metadata.xlsx` | Un fichier par type, sans suffixe `_post`. Colonnes `file, onset_s, fin, duree_annot_s, episode_ok, n_ok_pre, n_ok_post, fs_orig`, plus `dt_prec_s, dt_suiv_s` pour `faux`. `file` est de la forme `RC###.edf`. La fin de l'épisode est `fin`, utilisée directement. Pour un épisode présent dans `reactivite_P_episodes_toutes.csv`, `episode_ok` doit être vrai ; toute incohérence est signalée et l'épisode est écarté. `fs_orig` vaut 256 Hz. Les fantômes ont déjà une durée tirée parmi celles des épisodes réels du même fichier. |
| `riemann\inventaire_annotations.csv` | Toutes les annotations. Colonnes utiles `file, onset_s, duration_s, type, ignoree`. Sert à trouver les stimulations voisines : seules comptent les annotations dont `type` ∈ {`appel`, `clap`, `pince`, `mixte`} et dont `ignoree` est faux. Les annotations ignorées (traces de relecture « Viewed ») ne comptent jamais ; les autres événements (soins, aspiration…) ne comptent que pour `annotation_affichee` (§ 4.1). |
| `riemann\reactivite_P_eeg_toutes.csv` | EEG inclus (`eeg`, `pid`). |

L'appariement se fait sur l'EEG et sur `onset_s` arrondi au millième. Pour `file`, on retire l'extension `.edf` avant de comparer à `eeg`. Les métadonnées d'un épisode sont cherchées dans le fichier de son type (`faux` pour un fantôme). Chaque jointure se fait par clé, une ligne au plus de chaque côté : deux lignes de même clé aux valeurs différentes arrêtent la préparation, et toute ligne jointe doit vérifier `fin` ≥ `onset_s` : un écart de moins d'1 ms (écriture des nombres) est corrigé en `fin` = `onset_s`, un écart plus grand arrête la préparation. L'arrondi au millième ne sert qu'à la clé : le début et la fin d'un épisode sont lus sur la même ligne de métadonnées (`onset_s` non arrondi et `fin`). `--verifier` affiche le nombre de lignes des tables `riemann` qui ne trouvent pas de métadonnées, et le nombre d'incohérences ; 0 est attendu partout. Les fichiers `epochs` peuvent être placés ailleurs grâce à la clé facultative `dossier_epochs` de `config_local.yaml`.

**Voies EDF** : `Fp1, Fp2, T7, C3, C4, T8, O1, O2`, en référence d'enregistrement, plus une voie ECG si elle existe (nom contenant `ECG` ou `EKG`). À l'affichage, T7 s'appelle **T3** et T8 s'appelle **T4**.

**Mode `--verifier`** : il affiche seulement les noms de colonnes de chaque fichier, les effectifs par type, les noms de voies et la fréquence d'échantillonnage d'un EDF pris au hasard. Il n'affiche ni ligne de données, ni champ patient ou date de l'en-tête EDF, ni annotation. Si une colonne attendue manque, il le dit et s'arrête.

## 4. Préparation : `preparer_segments.py`

Lancée **par Grégoire**, sur son PC, avec `config_local.yaml` et la graine secrète. La graine est tirée par `secrets.randbits(32)` à la première exécution, puis écrite dans `relecture_secret\graine.txt`.

### 4.1 Éligibilité commune (vrais segments et fantômes)

- L'événement a été analysé par le pipeline : il figure dans `reactivite_P_episodes_toutes.csv`, avec des métadonnées dont `episode_ok` est vrai (§ 3).
- La fenêtre d'extraction [début − 45 s ; fin + 45 s] est entièrement dans l'enregistrement : 40 s affichées et 5 s de marge pour les filtres, de chaque côté.
- Les 8 électrodes sont présentes.
- On calcule, pour la clé seulement :
  - `voisin_s` : la distance à la plus proche **autre** annotation de stimulation (appel, clap, pince ou mixte, non ignorée), hors de l'épisode lui-même ;
  - `voisin_affiche` : vrai si une autre stimulation tombe dans [début − 40 s ; fin + 40 s] ;
  - `annotation_affichee` : vrai si une annotation non ignorée, de n'importe quel type, tombe dans [début − 40 s ; fin + 40 s], hors de l'épisode lui-même.

### 4.2 Phase 1 : appels (critère principal)

- **Appels** : **tous** les appels éligibles.
- **Fantômes** : N_F1 = arrondi(`ratio_fantomes` × n_appels).
  - Ils sont **répartis par EEG** en proportion du nombre d'appels retenus. Un arrondi aléatoire systématique permet d'atteindre N_F1 exactement.
  - Ils sont tirés parmi les fantômes éligibles de l'EEG dont la fenêtre affichée **ne recouvre** celle d'aucun segment retenu. À défaut, on prend un autre EEG du même patient ; sinon, n'importe quel EEG, et on le consigne.
  - Pas d'appariement des fantômes sur voisin_affiche. Les variables voisin_s, voisin_affiche et annotation_affichee sont calculées pour chaque segment et rangées dans la clé seulement.
- **Doublons** : une part `part_doublons` des segments uniques de la phase. Ils sont tirés de façon stratifiée (appels et fantômes) parmi les segments placés dans la première moitié des blocs.

### 4.3 Phase 2 : claps et pinces (exploratoire)

- **Claps** : pour chaque patient qui a au moins un clap éligible, on tire un de ses EEG au hasard, puis un clap au hasard dans cet EEG. On préfère un clap dont la fenêtre ne recouvre pas celle d'un segment de la phase 1.
- **Pinces** : même règle.
- **Paramètre** `n_par_patient_phase2` : `1` par défaut, ou `"eeg"` pour un par EEG.
- **Fantômes** : N_F2 = arrondi(`ratio_fantomes` × (n_claps + n_pinces)). Mêmes règles qu'en phase 1, sans recouvrement avec les segments des deux phases, et distincts de ceux de la phase 1.
- **Doublons** : une part `part_doublons`. Une fraction `1 − part_ancres_phase1` vient de la phase 2 ; le reste est fait de segments de la phase 1 : ce sont les **ancres**, qui mesurent la dérive du jugement d'une phase à l'autre.

### 4.4 Blocs et ordre de lecture

- **Blocs** de `taille_bloc` présentations.
  - **Ils ont la même composition pour L1 et L2.** L'ordre à l'intérieur d'un bloc est propre à chaque lecteur.
  - Si la lecture s'arrête en cours de route, les blocs terminés par les deux lecteurs restent appariés.
- **Stratification** : chaque bloc contient la même part de fantômes, à un segment près. Il contient aussi la même part de chaque type en phase 2, et de chaque tertile de `q` parmi les appels en phase 1.
- **Segments d'un même EEG** : ils sont répartis dans des blocs différents autant que possible. Dans l'ordre de lecture, ils ne sont jamais à moins de 5 positions l'un de l'autre.
- **Doublons**
  - La première présentation tombe dans la première moitié des blocs, la seconde au moins 3 blocs plus tard.
  - Les ancres sont réparties dans toute la phase 2.
  - Chaque présentation est **un segment stocké à part entière**, avec un identifiant différent.
- **Entraînement** : `n_entrainement` segments **hors étude** (claps, pinces et fantômes non retenus), placés au début du paquet de phase 1 et marqués comme tels. Ils ne sont pas analysés.

### 4.5 Extraction du signal

- Lecture avec `mne.io.read_raw_edf`, en ne gardant que les voies utiles et la fenêtre [début − 45 s ; fin + 45 s], gardée telle quelle dans le cache du dossier secret.
- Rééchantillonnage à **256 Hz** si la fréquence d'origine diffère, avec un filtre anti-repliement (`resample_poly`). Les EDF de l'étude sont à 256 Hz (`fs_orig`) : c'est une sécurité.
- Stockage **en référence d'enregistrement**, la moyenne étant retirée sur chaque voie. Les montages et les filtres sont calculés par l'application.
- Quantification en **int16**, avec une échelle par voie et par segment (en µV par pas). La résolution doit être de 0,1 µV ou mieux, sauf si l'amplitude l'interdit, ce qu'on consigne.
- **Fenêtre fixe dans le paquet** : `construire_paquets.py` découpe dans le cache, pour chaque segment, la même fenêtre autour du **début** de la stimulation : la fenêtre affichée (`fenetre_affichee_s`, relative au début) plus la marge de filtrage de chaque côté, soit [début − 45 s ; début + 45 s]. Tous les segments ont ainsi exactement la même taille, le même `i_t0` et la même longueur utile, ce qui empêche de distinguer un fantôme, un type ou un doublon par la taille ou par la géométrie. Aucun nouveau tirage ni aucune nouvelle extraction : le cache couvre cette fenêtre, ce que le script vérifie avant de construire.
- Métadonnées de chaque segment, toutes chiffrées et **rien d'autre** (l'application refuse un segment qui en porte d'autres) :
  - `store_id` ;
  - `fs` (256) ;
  - les voies canoniques : `Fp1, Fp2, T3, C3, C4, T4, O1, O2`, et `ECG` si elle existe, avec `ecg_present` ;
  - les échelles ;
  - `i_t0`, `n_utile` et `n_total`, identiques pour tous les segments.
- La durée de la stimulation n'est **pas** transmise à l'application : elle reste uniquement dans la clé secrète (`onset_s`, `fin_s`).

### 4.6 Paquets produits

- Les paquets sont construits par un script séparé, **`construire_paquets.py`**, sans nouveau tirage. Il lit la clé, les plans et le cache des signaux dans le dossier secret. Avant de construire, il vérifie que leurs SHA-256 correspondent au journal de préparation et aux engagements, et il refuse en cas d'écart. Il refuse aussi d'écraser des paquets ou des mots de passe existants, sauf avec `--forcer`.
- Il produit `paquets/paquet_L1_phase1.relec` et `paquets/paquet_L2_phase1.relec`, puis les mêmes pour la phase 2, tous en une fois. Ceux de la phase 2 ne sont distribués que plus tard. Chaque paquet contient tous les segments de la phase et le plan de lecture de ce lecteur, en plus des segments d'entraînement en phase 1. Chaque paquet a son propre mot de passe.
- Après la construction, il fait les contrôles du § 4.9 et supprime les paquets si l'un d'eux échoue. Il n'affiche aucun mot de passe en console.
- Plus tard, `paquet_CONS_phaseX.relec`, produit par `discordances.py` (§ 7).
- Un `paquet_demo.relec`, **synthétique**, sert aux essais (`outils/generer_paquet_demo.py`). Il est généré à la construction du site. Son mot de passe de démonstration a le format du § 1.4 ; il est affiché sur l'écran de démo et tapé par l'utilisateur, pour que la démo fasse suivre le vrai parcours.

### 4.7 Dossier secret (`relecture_secret\`, sur le PC de Grégoire, hors du dépôt)

Ce dossier n'est ni distribué, ni versionné, ni placé dans un cloud. Une copie est rangée sur le stockage sécurisé du CHU.

| Fichier | Contenu |
|---|---|
| `cle_segments.csv` | **La table de correspondance du tirage**, une ligne par présentation. Colonnes : `presentation_id, store_id, phase, bloc, rang_L1, rang_L2, categorie (appel/clap/pince/fantome/entrainement), doublon_de, ancre_phase1, eeg, pid, onset_s, fin_s, q_IR, tertile_q, voisin_s, voisin_affiche, annotation_affichee, recouvrement`. |
| `graine.txt` | La graine du tirage. |
| `mots_de_passe.txt` | Un mot de passe par paquet, au format du § 1.4. Écrit par `construire_paquets.py`, seulement ici. |
| `paquets/` | Les paquets `.relec`, avant leur distribution. |
| `cache_signaux_phaseX.h5` | Les signaux extraits, en clair. Ils servent au paquet de consensus et à la vérification. |
| `rapport_preparation.md` | Voir § 4.8. |
| `journal_preparation.txt` | Versions, paramètres et SHA-256 de chaque sortie. |
| `journal_paquets.txt` | Versions, SHA-256 des entrées vérifiées et des paquets, résultat des contrôles. |
| `plan_CONS_phaseX.csv`, `journal_consensus_phaseX.txt` | Plan du paquet de consensus (avec le segment de chaque présentation) et traçabilité de `discordances.py`. |
| `releve_phaseX.csv`, `releve_long_phaseX.csv`, `consensus_phaseX.csv`, `journal_levee_phaseX.txt` | Sorties de `lever_aveugle.py` (§ 7). |

`preparer_segments.py` écrit aussi `engagements/phaseX.json` **dans le dépôt**. Ce fichier contient les SHA-256 de `cle_segments.csv`, de la graine et des plans, la version du code et la date. `construire_paquets.py` y ajoute les SHA-256 des paquets. Grégoire committe les engagements des deux phases **ensemble, une seule fois**, avant de distribuer les paquets de phase 1.

### 4.8 Rapport de préparation, à valider par Grégoire avant toute distribution

Il contient :
- les effectifs par phase, catégorie, EEG et patient ;
- les exclusions et leur motif (bords de l'enregistrement, voies manquantes) ;
- la distribution de `voisin_s` et les parts de `voisin_affiche` et d'`annotation_affichee`, vrais segments contre fantômes ; le rapport précise qu'elles sont calculées sur [début − 40 s ; fin + 40 s] et qu'elles seront recalculées à l'analyse sur la fenêtre affichée ;
- les durées de stimulation par catégorie ;
- la composition de chaque bloc ;
- l'écart entre les deux présentations de chaque doublon ;
- la distribution de `q` dans l'échantillon, comparée à celle de tous les éligibles ;
- les voies plates.

### 4.9 Contrôles automatiques avant distribution

- Ni le contenu déchiffré d'un paquet ni ses en-têtes en clair ne contiennent `RC\d{3}`, `PT\d+`, `NEU\d+`, une date, une heure ou un nom de fichier EDF.
- Les identifiants sont aléatoires et ne révèlent ni l'ordre du tirage, ni la catégorie.
- Tous les segments chiffrés d'un paquet ont **exactement** la même taille.
- Les effectifs sont conformes ; aucun `store_id` n'est présenté deux fois.
- Les doublons sont à au moins 3 blocs d'écart, et les segments d'un même EEG à au moins 5 positions.
- Chaque bloc contient la proportion cible de fantômes, à un segment près.
- Le déchiffrement d'essai de chaque paquet redonne les signaux du cache, à la quantification près.

## 5. Format du paquet chiffré (`.relec`)

- **Disposition du fichier** (entiers petit-boutistes sauf mention) : le mot magique `RELEC1` (6 octets), la longueur de l'en-tête (uint32), l'en-tête JSON, puis les blocs chiffrés n° 0, 1, …, tous de la même taille.
- **En-tête en clair** : un JSON court : `version_format`, `kdf` (`PBKDF2-SHA256`), `iterations` (600000), `sel` (base64, 16 octets), `taille_bloc_chiffre` et `n_blocs_chiffres`.

  Rien d'autre en clair : ni lecteur, ni phase, ni effectif réel. Le **nombre de blocs** et la **taille du fichier** sont en revanche visibles.
- **Bloc chiffré n° 0, l'index**, complété par des zéros jusqu'à la taille d'un bloc. Il contient :
  - le code du lecteur et la phase ;
  - l'identifiant du paquet ;
  - `version_app_attendue` ;
  - le plan (`rang, bloc, presentation_id, store_id, entrainement`) ;
  - la correspondance entre `store_id` et numéro de bloc chiffré ;
  - les réglages d'affichage (`config_lecture`) ;
  - la géométrie des segments (nombre de voies, nombre d'échantillons).
- **Blocs chiffrés suivants** : un segment chacun, tous de la même taille. Le clair d'un segment contient ses métadonnées (JSON, dans une zone de taille fixe), puis le signal en int16, voie par voie, sur les 9 voies (`Fp1, Fp2, T3, C3, C4, T4, O1, O2, ECG`), complété par des zéros (ECG à zéro s'il manque). Les segments sont placés dans le fichier selon une permutation aléatoire.
- **Chiffrement de chaque bloc** :
  - AES-256-GCM, avec un IV aléatoire de 12 octets propre à chaque bloc ; un bloc = IV | chiffré | tag (16 octets) ;
  - données associées (AAD) de l'index = mot magique, longueur et en-tête en clair, octet pour octet : on ne peut pas modifier l'en-tête ;
  - données associées d'un segment = identifiant du paquet (ASCII) ‖ numéro du bloc (uint32 gros-boutiste), pour qu'on ne puisse ni intervertir ni substituer des blocs.
- **Mot de passe** : saisie insensible à la casse ; les tirets et les espaces sont ignorés ; le collage est accepté.
- **Lecture côté navigateur** : seulement l'en-tête et l'index à l'ouverture. Chaque segment est lu ensuite à la demande, par `File.slice`, puis déchiffré en mémoire. Le fichier n'est jamais entièrement en mémoire.
- **Production côté Python** avec la bibliothèque `cryptography` (`AESGCM`, `PBKDF2HMAC`), dans `preparation/relec.py`. Un test d'interopérabilité vérifie qu'un paquet produit en Python se déchiffre dans le navigateur (§ 9).
- **Taille indicative** : quelques centaines de Mo par paquet. Les paquets circulent par un **partage sécurisé du CHU** ou une clé USB chiffrée. **Jamais par GitHub, ni par un cloud grand public.**

## 6. Application web

### 6.1 Ouverture et première utilisation

- On ouvre l'URL **versionnée** du site, `https://<organisation>.github.io/<depot>/v1.0/`. Les versions restent publiées côte à côte. Une version n'est jamais modifiée pendant l'étude : toute correction devient une nouvelle version, consignée.
- **Chargement du paquet**, à chaque session :
  1. on choisit le fichier `.relec` ;
  2. on tape le mot de passe, qui n'est jamais stocké ;
  3. l'application déchiffre l'index et contrôle la version : si elle ne correspond pas à `version_app_attendue`, un avertissement s'affiche et l'écart est consigné.
- **Première utilisation**, une fois par lecteur et par navigateur :
  - **profil** : code (lu dans le paquet), initiales, spécialité, années de lecture d'EEG, EEG de réanimation lus par mois, DIU d'EEG (oui ou non). Pour le code `CONS`, le profil se réduit aux initiales des deux relecteurs (§ 6.6) ;
  - **calibration de l'écran** : on ajuste un rectangle à la largeur d'une carte bancaire (85,60 mm), ce qui donne des pixels CSS par mm. Zoom libre, mais l'outil fait refaire la calibration à chaque changement de zoom : la calibration est enregistrée avec son `devicePixelRatio` ; s'il change (détecté par la requête média de résolution, le redimensionnement et une vérification chaque seconde), la lecture s'interrompt et la calibration est redemandée avant toute lecture ; la lecture reprend ensuite à la même page, avec la nouvelle calibration (sensibilité en µV/mm et base de temps en mm/s exactes). Hors de l'écran de lecture, la calibration est redemandée avant le segment suivant. Le rectangle part de l'ancienne largeur ramenée au nouveau zoom ;
  - **consignes** (annexe A), à lire et à valider (case « J'ai lu et compris ces consignes ») ; l'empreinte SHA-256 du texte validé est consignée.
  - Profil, calibration et empreinte des consignes sont gardés dans une base propre au lecteur (`relecture_lecteur_<code>`, magasin `meta`) : ils ne sont pas redemandés pour un autre paquet du même lecteur dans le même navigateur. Ils sont recopiés dans la base du paquet et consignés dans son journal.
- **Mode démo** : un bouton charge `paquet_demo.relec` (synthétique) depuis le site, pour essayer l'outil sans aucune donnée réelle. Le mot de passe de démonstration est affiché à l'écran, et l'utilisateur le tape. Ce paquet est généré à chaque construction du site et n'est jamais versionné.
- **Zone de tracé étroite** : le seuil porte sur la **largeur physique du tracé**, calculée à partir de la calibration (largeur du tracé en px CSS / px par mm), et non sur la largeur de la fenêtre en px CSS, qui dépend de la mise à l'échelle du système et du zoom. Sous `largeur_trace_min_mm` (annexe D : 300 mm), un bandeau non bloquant s'affiche pendant la lecture : « Zone de tracé étroite (X cm) : en page de N s, la base de temps est de Y mm/s. Si possible, utilisez un écran plus grand (22 pouces ou plus). Sinon, agrandissez la fenêtre au maximum. Vous pouvez aussi réduire le zoom du navigateur (Ctrl et −) pour gagner un peu de place : l'outil vous fera alors refaire la calibration. » (X, N et Y suivent la page et la largeur). Il se ferme par un bouton « J'ai compris » et revient à la session suivante. Chaque apparition, disparition (tracé devenu assez large, ou fin de l'écran de lecture) et fermeture est consignée (`bandeau_largeur` : `evenement` = `affiche`, `masque` ou `ferme`, `largeur_fenetre_px`, `page_s`, `largeur_trace_px`, `largeur_trace_dixiemes_mm`, `mm_par_s_milliemes`). Le guide du relecteur recommande un écran de 22 pouces ou plus et une fenêtre maximisée.

### 6.2 Entraînement

Les segments d'entraînement passent dans la même interface, signalés comme tels. Ils ne sont pas analysés. Une fois que chacun les a cotés seul, L1 et L2 **peuvent** comparer leurs réponses pour harmoniser les définitions. Cela ne vaut que pour l'entraînement.

### 6.3 Écran de lecture

- **Montages**, tous affichés sur la même page (définis dans `montages.json`, dans le code ; à faire valider par les relecteurs) :
  - **en haut**, le bipolaire longitudinal en 8 dérivations : Fp1–T3, T3–O1, Fp1–C3, C3–O1, Fp2–C4, C4–O2, Fp2–T4, T4–O2 ;
  - **en dessous**, après un trait horizontal, le bipolaire transverse en 5 dérivations : Fp1–Fp2, T3–C3, C3–C4, C4–T4, O1–O2 ;
  - **tout en bas**, l'**ECG** s'il existe, avec un gain séparé (100 µV/mm par défaut) ;
  - les 13 dérivations EEG partagent le même gain et la même base de temps ; le nom de chaque dérivation est écrit à gauche de sa trace.
- **Convention clinique** :
  - une dérivation A–B vaut V(A) − V(B) ;
  - la négativité est vers le haut ;
  - les traces peuvent se chevaucher, sans écrêtage.
- **Pages** :
  - 10, 20 ou 30 s ; le bouton de la barre d'outils affiche la longueur en cours, et ce bouton ou la touche `P` passent de 10 à 20, puis 30, puis 10 s ; 20 s par défaut ; au changement de longueur, la page garde son centre, puis est bornée ;
  - à l'ouverture, la page est **centrée sur t = 0** ;
  - les flèches `←` et `→` passent à la page précédente ou suivante, `Maj` + flèche avance d'une demi-page, et `Origine` recentre la page ;
  - la navigation est bornée à [−40 s ; +40 s] autour du début de la stimulation, pour tous les segments (`fenetre_affichee_s`) ; la frise de position couvre le même intervalle, −40 s au bord gauche et +40 s au bord droit, le marqueur au milieu, avec un repère libellé toutes les 10 s (« −40 s »… « Stim »… « +40 s ») ; la barre de la page avance vers la droite avec « page suivante » et touche le bord gauche sur la première page, le bord droit sur la dernière ; un clic sur la frise ouvre la page qui contient l'instant visé.
- **Temps** : axe en secondes relatives, de −40 à +40, avec une grille verticale toutes les secondes. La base de temps effective est affichée en mm/s.
- **Marqueur** : une seule ligne verticale « Stim » à t = 0 (début de la stimulation), sans bande ni ligne de fin. Le marqueur, l'axe et la frise sont strictement identiques pour tous les segments.
- **Sensibilité** :
  - **10 µV/mm à l'ouverture**, avec la valeur en cours **affichée en permanence** (« Sensibilité : 10 µV/mm ») ;
  - modifiable par une liste déroulante, par des boutons `+` / `−` ou par `↑` / `↓`, avec les paliers 3, 5, 7, 10, 15, 20, 30, 50, 70 et 100 µV/mm ;
  - une barre d'échelle de 50 µV sur 1 s.
- **Filtres**, réglables par un menu. Le bouton qui l'ouvre, à côté de la sensibilité, affiche en permanence les filtres actifs (« Filtres : 0,5–70 Hz · 50 Hz ▾ » ; le coupe-bande n'y figure que s'il est actif) et se colore quand un réglage diffère des valeurs par défaut ; la touche `F` ouvre et ferme aussi le menu :
  - par défaut : passe-haut 0,5 Hz, passe-bas 70 Hz et coupe-bande 50 Hz actif ;
  - autres choix : passe-haut 0,16, 0,5, 1 ou 2 Hz ; passe-bas 15, 30, 35 ou 70 Hz ; coupe-bande actif ou non ;
  - mise en œuvre : Butterworth d'ordre 2, à phase nulle, appliqué à tout l'extrait de ±45 s. Le coupe-bande est un `iirnotch` de Q = 30.
  - Les **coefficients SOS** sont calculés une fois, en Python, pour 256 Hz et pour chaque réglage, puis rangés dans le code (`filtres_sos.json`, sans donnée patient). Le navigateur se contente de les appliquer, avec le même remplissage aux bords que `scipy.signal.sosfiltfilt`.
- **Réglages qui suivent le lecteur** : sensibilité, filtres et longueur de page restent en place d'un segment à l'autre, sans retour automatique aux valeurs par défaut. Chaque changement est journalisé.
- **Rendu** : Canvas 2D. Il doit tenir 30 s × 14 traces sans ralentissement.
- **En-tête** : seulement « Phase x — bloc y/Y — segment n/N », plus une barre de progression.

### 6.4 Cotation (panneau latéral toujours visible ; souris **et** raccourcis clavier)

| Question | Boutons (raccourci) | Règle |
|---|---|---|
| **Réactivité EEG à la stimulation marquée ?** | `Oui` (`O`), `Non` (`N`), `Ininterprétable` (`I`) | Obligatoire, un seul choix |
| **Si oui : type** (plusieurs choix possibles) | `Accélération du rythme de base` (`A`) ; `Ralentissement` (`R`) ; `SIRPIDs` (`S`) ; `Autre` (`X`), qui ouvre un champ de texte libre | Au moins un type si `oui`. Types grisés si `non` ou `ininterprétable`. Texte obligatoire si `Autre` |
| **Artefact** (une seule case) | `Artefact` (`T`) | Facultatif, toujours actif, quelle que soit la réponse |

- `Entrée`, ou le bouton `Valider`, enregistre et passe au segment suivant. Une cotation incomplète est refusée, avec un message.
- `Ctrl+Z`, ou le bouton « Rouvrir la précédente », rouvre la **dernière** cotation validée, une seule fois. C'est journalisé.
- `Échap` met en pause.
- **Clavier français** :
  - les raccourcis utilisent des lettres et des flèches, jamais les chiffres de la rangée du haut ; `P` (longueur de page) et `F` (menu des filtres) ne recouvrent aucun raccourci de cotation ;
  - ils sont lus par caractère (`KeyboardEvent.key`) et testés en AZERTY et en QWERTY ;
  - quand le champ de texte d'`Autre` a le focus, les lettres servent à écrire ;
  - les flèches, `Entrée` et l'espace n'agissent pas sur la page du navigateur (`preventDefault`).

### 6.5 Déroulement

- **Blocs.** À la fin de chaque bloc :
  1. l'export se télécharge automatiquement, dans le geste même de la dernière validation du bloc (§ 6.7) ;
  2. un écran affiche le nom exact du fichier et l'endroit où le navigateur l'a probablement rangé (dossier Téléchargements), propose « Télécharger à nouveau », rappelle de l'envoyer à Grégoire et conseille une pause ;
  3. le lecteur choisit de continuer ou de quitter.
- **Reprise** exacte après une fermeture ou un plantage. On recharge le paquet, on retape le mot de passe, et la lecture repart à la présentation en cours.
- **Pas de retour** sur une ancienne réponse, sauf `Ctrl+Z` sur la dernière.
- **Verrouillage** après 15 minutes d'inactivité (`verrouillage_inactivite_min`, annexe D) : le signal et la clé dérivée sont effacés de la mémoire, et le mot de passe est redemandé.
  - Au déverrouillage, la clé est redérivée à partir du mot de passe et l'index est redéchiffré ; son empreinte SHA-256 doit être celle de l'index ouvert au départ, sinon le paquet est refusé.
  - Un mauvais mot de passe laisse l'écran verrouillé, sans rien perdre : la page, les pages vues et la cotation en cours sont reprises telles quelles, et le temps actif ne compte pas la période verrouillée.
  - Entrées consignées : `verrouillage`, `deverrouillage`, `deverrouillage_refuse`.

### 6.6 Mode consensus

Le paquet `paquet_CONS_phaseX.relec` est produit par `discordances.py`.

- Code `CONS` ; les deux relecteurs sont ensemble devant le même écran. Le profil enregistre leurs deux initiales (`initiales_l1`, `initiales_l2`), différentes l'une de l'autre, et rien d'autre.
- Même interface, mêmes questions, même case artefact.
- **Les réponses individuelles n'apparaissent nulle part** : ni à l'écran, ni dans le paquet `CONS`, ni dans l'export du consensus. L'application n'a aucun champ pour elles.
- Le temps est enregistré.

### 6.7 Enregistrement, traçabilité et progression

- **Stockage local** dans IndexedDB, dans une base propre à chaque lecteur et à chaque paquet (`relecture_<code>_<id_paquet>`), avec trois magasins : `journal`, `reponses` et `meta`. Le signal n'y est **jamais** stocké. L'application demande `navigator.storage.persist()` pour que le navigateur n'efface pas la base, à l'ouverture puis à chaque fin de bloc. L'état est consigné (entrée `stockage`) à la première réponse de la session, puis seulement s'il change. Tant qu'il est refusé, un bandeau non bloquant s'affiche : « Votre navigateur peut effacer vos réponses : exportez à chaque fin de bloc. Chrome ou Edge recommandés. » Un paquet ne s'ouvre que dans un seul onglet à la fois.
- **Ce qui est stocké**
  - **Profil** et **calibration** (magasin `meta`), recopiés depuis la base du lecteur (§ 6.1). Le magasin `meta` garde aussi, hors du journal, le temps actif de la présentation en cours (`chrono`), sauvegardé toutes les 5 s et quand la page est masquée ou fermée.
  - **Réponses**, une par présentation, **toutes en entiers** (aucun nombre à virgule) :
    - identification : `lecteur, phase, bloc, rang, presentation_id, store_id, entrainement` ;
    - réponse et types : `reponse (oui/non/ininterpretable), type_acceleration, type_ralentissement, type_sirpids, type_autre, autre_texte, artefact` ;
    - temps : `t_affichage_ms` et `t_validation_ms` (ms depuis l'époque Unix), `duree_active_ms`, sans les inactivités de plus de 3 min, cumulée sur toutes les sessions où la présentation a été affichée depuis sa dernière validation ou réouverture, et `n_sessions`, le nombre de ces sessions ;
    - lecture et réglages : `n_pages_vues, longueur_page_finale` (s), `mm_par_s_final_milliemes` (base de temps à la validation, en millièmes de mm/s ; les relevés de `lever_aveugle.py` la donnent en mm/s, colonne `mm_par_s_final`), `sensibilite_finale` (µV/mm), `filtres_finaux` = `{passe_haut_mHz, passe_bas_mHz, coupe_bande}`, `rouverte` ;
    - traçabilité : `version_app, sha256_paquet`.
  - **Journal en ajout seul** : chaque action est consignée (ouverture, empreinte du paquet, calibration, affichage d'une présentation, navigation, changement de sensibilité, de filtre ou de page, validation, réouverture, pause et reprise, fin de bloc, export, import, bandeau de largeur, zoom modifié, version différente, verrouillage, quitter).
    - Entrée : `{n, session, horodatage_ms, t_mono_ms, type, details, empreinte_precedente, empreinte}`. `session` est un identifiant aléatoire tiré à chaque ouverture ; `t_mono_ms` vient de `performance.now()`.
    - `empreinte` = SHA-256 (hexadécimal) du **JSON canonique** de l'entrée privée de son champ `empreinte` ; la première entrée a pour `empreinte_precedente` 64 zéros. C'est une **chaîne d'empreintes** : toute modification après coup devient détectable.
    - JSON canonique, identique dans l'application et en Python : `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")`. Clés en lettres ASCII, chiffres et `_` ; nombres entiers seulement.
    - Pages affichées : `affichage` porte `rang, bloc, presentation_id, debut_ms, page_s, largeur_trace_px, largeur_trace_dixiemes_mm, mm_par_s_milliemes` ; `navigation` porte `rang, action, debut_ms` ; `longueur_page` porte `rang, page_s, debut_ms, largeur_trace_px, largeur_trace_dixiemes_mm, mm_par_s_milliemes` (largeur du tracé en px et base de temps en millièmes de mm/s, depuis la version 1.0.0-rc4 ; largeur physique du tracé en dixièmes de mm, entière, depuis la version 1.0.0-rc5). `debut_ms` est le début de la page affichée (ms, relatif au marqueur), après recentrage ou bornage. Ces champs suffisent à reconstituer les portions affichées sans réimplémenter les règles de navigation. `debut_ms` d'`affichage` et de `longueur_page`, et `page_s` d'`affichage`, existent depuis la version 1.0.0-rc3 : pour les journaux plus anciens, `suivi/portion.py` revient aux règles de navigation.
    - La chaîne s'ouvre, à chaque session, par une entrée `ouverture` : `lecteur, id_paquet, version_app, commit_app`. Le `sha256_paquet`, calculé en flux (tranches de 4 Mo, dans un Web Worker), est consigné dans une entrée `empreinte_paquet` dès qu'il est connu.
    - **Les réponses se reconstruisent à partir du seul journal** : chaque entrée `validation` contient la réponse complète, et chaque `reouverture` (Ctrl+Z) son rang. La réponse en vigueur est la dernière validation du rang, sauf si une réouverture l'a suivie.
- **Sauvegarde** après chaque validation : la réponse et son entrée de journal s'écrivent dans la même transaction.
- **Reprise** : à l'ouverture, la chaîne locale est vérifiée et rejouée ; elle doit redonner exactement les réponses stockées.
- **Export** `export_<code>_phase<x>_bloc<yy>_<AAAAMMJJ-HHMM>.json`, produit automatiquement en fin de bloc et à la demande. Le bloc d'entraînement s'exporte sous `bloc00`. Le téléchargement de fin de bloc part dans le geste de la dernière validation, pour que le navigateur ne le bloque pas.
  - Il est **cumulatif** : `format, version_app, commit_app, exporte_le, id_paquet, lecteur, phase, sha256_paquet, profil, calibration, reponses, n_entrees, empreinte_tete, journal`.
  - Il ne contient **aucune donnée patient** : seulement des identifiants aléatoires et des réponses.
  - Il est envoyé à Grégoire par la messagerie du CHU.
- **Import d'une sauvegarde** : un export peut être réimporté pour reprendre la lecture sur un autre ordinateur ou dans un autre navigateur. Le profil le suit ; la calibration, propre à l'écran, est refaite. Il est refusé si la chaîne, `n_entrees`, l'empreinte de tête ou le rejeu des réponses ne concordent pas, s'il ne correspond pas au paquet (`id_paquet`, lecteur, `sha256_paquet`), ou si la base locale n'est ni vide ni un préfixe de la chaîne importée.
- **Vérification hors de l'application** : `python suivi/chaine.py <export.json> …` applique les mêmes contrôles (chaîne, tête, `n_entrees`, rejeu). Avec plusieurs exports d'un même lecteur et d'un même paquet, il vérifie aussi que chacun prolonge le précédent (rangés par nombre d'entrées). `suivi.py` et `lever_aveugle.py` s'appuieront sur ce module.
- **Progression visible par le lecteur** : blocs terminés, présentations restantes, temps estimé (médiane du temps actif par présentation × présentations restantes).
- **Progression suivie par Grégoire** : avec `suivi.py`, à partir des exports (§ 7).

### 6.8 Sécurité dans le navigateur

- **CSP** posée en `<meta>` : `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'`. Un test vérifie sa présence et son contenu dans le site construit.
- Aucune ressource tierce, et aucun service worker qui mettrait des données en cache.
- La clé dérivée est stockée comme `CryptoKey` non exportable. Les tampons de signal sont mis à zéro quand on change de segment.
- Aucun `console.log` de données.

## 7. Scripts côté Grégoire

- **`suivi.py`** lit tous les exports d'un dossier et produit `suivi_progression.html`, avec pour chaque lecteur :
  - les blocs faits et la dernière activité ;
  - le temps médian par segment ;
  - la répartition des réponses, **sans levée d'aveugle** ;
  - la part d'artefacts ;
  - le contrôle d'intégrité : la chaîne est valide, et chaque export prolonge bien le précédent ;
  - la portion de la fenêtre réellement affichée (`suivi/portion.py`) : la part des réponses dont au moins 39 s des 40 s qui suivent le marqueur ont été affichées, et la liste des réponses validées avec moins de 30 s affichées après le marqueur (bloc, rang). Rien n'impose une durée minimale de lecture dans l'application.
- **`portion.py`** calcule, pour chaque réponse, `vu_avant_s` et `vu_apres_s` : les secondes de [−40 ; 0[ et de [0 ; 40] affichées au moins une fois, sur toutes les sessions (union des pages lues dans le journal). Pour les entrées sans `debut_ms`, il applique les règles de navigation de ces versions : page de 10 s (la page par défaut d'alors) à chaque session, longueur de page gardée d'un segment à l'autre, page centrée sur t = 0 à l'affichage, centre gardé au changement de longueur, bornage. `python suivi/portion.py <export.json> [--regles]` les affiche par rang.
- **`discordances.py`** lit les exports de L1 et L2 d'une phase et retient les segments uniques dont les **premières** présentations divergent (oui/non, oui/ininterprétable, non/ininterprétable). Il en tire `paquet_CONS_phaseX.relec`, à partir du cache des signaux, dans un nouvel ordre et avec de nouveaux identifiants. Il n'utilise pas la clé.
  - Les exports sont reconnus par le SHA-256 de leur paquet, tel qu'engagé dans `engagements/phaseX.json`. Ils doivent être intègres (chaîne, rejeu, chaque export prolongeant le précédent) et complets ; sinon, refus.
  - La correspondance entre présentations et segments vient du cache. La première présentation d'un segment est, pour chaque lecteur, celle qu'il a lue en premier. En phase 2, les segments déjà présents en phase 1 sont écartés.
  - Le paquet a la même taille de bloc que ceux des relecteurs ; il est vérifié par déchiffrement d'essai (§ 4.9). Sorties dans le dossier secret : le paquet, `plan_CONS_phaseX.csv` (vide s'il n'y a aucune discordance), une ligne de `mots_de_passe.txt` (rien en console) et `journal_consensus_phaseX.txt`. Pas d'écrasement sans `--forcer`.
- **`lever_aveugle.py`**
  1. Il refuse de tourner tant que L1, L2 et CONS ne sont pas complets, sauf avec `--partiel`, ce qui est consigné.
  2. Il vérifie les chaînes d'empreintes (même avec `--partiel`) et écrit le SHA-256 de chaque export final, son empreinte de tête et celle de chaque paquet dans `engagements/verrou_phaseX.json`, puis s'arrête. Ce fichier doit être committé **avant** la fusion : relancé, le script vérifie qu'il est committé à l'identique et qu'il correspond toujours aux exports, sinon il refuse.
  3. Il fusionne les exports et la clé, et écrit `releve_phaseX.csv` (une ligne par présentation de la clé, avec les réponses de L1 et de L2, dont `vu_avant_s` et `vu_apres_s`), `releve_long_phaseX.csv` (une ligne par lecteur, L1, L2 et CONS, et par présentation : `lecteur, presentation_id, store_id`, réponse, types, artefact, temps, `n_sessions`, `vu_avant_s`, `vu_apres_s`, puis les colonnes de la clé, celles du segment pour une présentation du consensus) et `consensus_phaseX.csv` (une ligne par segment unique : L1 et L2 à la première présentation, CONS, réponse finale et son origine : accord, consensus ou manquante). La réponse finale est la réponse commune si L1 = L2, et la réponse CONS sinon.
  4. Il ne fait aucune statistique au-delà des effectifs.

  Ses sorties vont dans `relecture_secret\`, jamais dans le dépôt.

## 8. Dépôt git et hygiène

- **Arborescence**

```
relecture-reactivite-eeg/
  CAHIER_DES_CHARGES.md      CLAUDE.md      README.md
  .gitignore                 config_local.exemple.yaml
  preparation/               # preparer_segments.py, format_relec.py, generer_base_synthetique.py
  suivi/                     # suivi.py, discordances.py, lever_aveugle.py, portion.py, chaine.py, exports.py
  web/                       # application (TypeScript + Vite), montages.json, filtres_sos.json
  tests/                     # pytest et Playwright ; données synthétiques générées à la volée
  engagements/               # empreintes SHA-256 seulement
  docs/                      # guide de l'investigateur
  .github/workflows/         # tests, contrôle d'absence de données, build et déploiement Pages
```

- **`.gitignore`** : voir l'annexe E. Il est posé **au premier commit**.
- **Garde-fous**, qui bloquent un commit et un push :
  - un hook `pre-commit` ;
  - la même vérification dans GitHub Actions, sur chaque push.

  Ils refusent :
  - tout fichier `.edf`, `.bdf`, `.fif`, `.h5`, `.hdf5`, `.npz`, `.npy`, `.mat`, `.csv`, `.xlsx`, `.relec` ou `.db` ;
  - tout `export_*.json` ;
  - tout fichier de plus de 1 Mo ;
  - tout texte qui contient `RC\d{3}`, `PT\d+` ou `NEU\d+`.

  Seules exceptions : les fichiers listés dans `web/` (`montages.json`, `filtres_sos.json`, `package.json`, etc.) et `engagements/*.json`, ces derniers contrôlés pour ne contenir que des empreintes.
- **Recherche de secrets** (de type gitleaks) dans la CI.
- **GitHub Actions**
  1. Tests Python et web, sur des données synthétiques générées dans le job.
  2. Build.
  3. Déploiement Pages dans un dossier versionné `/vX.Y/`, une copie figée par tag `v*` (`outils/construire_site.py`, workflow `pages.yml`). Le paquet démo est généré dans le job à partir du générateur synthétique.

  Les artefacts du job ne contiennent jamais de donnée réelle, puisqu'aucune n'existe côté GitHub.
- **Visibilité** : le dépôt peut être public, car il ne contient que du code. Si l'organisation le permet, on le garde privé, mais **le site Pages est public de toute façon**. C'est sans conséquence, puisqu'il ne sert que du code.

## 9. Tests

- **Python (pytest)**
  - tirage : déterminisme à graine égale, contraintes du § 4.9 ;
  - extraction : sur des EDF synthétiques générés à la volée (une douzaine de 20 min, 8 voies et ECG à 256 Hz, libellés variés, stimulations rapprochées, et un EDF à 512 Hz pour tester le rééchantillonnage) ;
  - pseudonymisation ;
  - format `.relec` : chiffrement, AAD, taille constante des blocs, déchiffrement d'essai ;
  - scripts du § 7 (`tests/test_suivi.py`), sur des paquets construits par le vrai chemin de préparation et des exports simulés au format de l'application (`outils/exports_synthetiques.py`) : discordances attendues retenues, seconde présentation d'un doublon et ancre écartées, paquet de consensus conforme ; chaînes falsifiées, exports incomplets ou d'un autre paquet refusés ; verrou accepté par le garde-fou, fusion refusée tant qu'il n'est pas committé ou s'il ne correspond plus aux exports ; levée partielle consignée.
- **Web, unitaires (Vitest)**
  - montages : la différence, et la négativité vers le haut ;
  - filtres : écart inférieur à 1 % par rapport aux sorties de `scipy` de référence, générées par la CI ;
  - calibration et sensibilité : une sinusoïde de 10 Hz et 100 µV crête à crête mesure 10 mm (± 0,5 mm) à 10 µV/mm ;
  - chaîne d'empreintes : JSON canonique et empreintes identiques à Python, dans les deux sens (test croisé), détection des altérations ;
  - SHA-256 du paquet en flux, égal à `hashlib` ;
  - règles de validation de la cotation.
- **Bout à bout (Playwright, avec Chromium, Firefox et WebKit)**
  - parcours complet (`bout_en_bout.spec.ts`) : charger le paquet démo depuis le site, première utilisation, entraînement, deux blocs complets avec leurs exports, verrouillage en plein bloc puis déverrouillage avec reprise exacte, rechargement et reprise, import d'une sauvegarde dans un navigateur vierge ; puis tous les exports revérifiés par `suivi/chaine.py` (chaînes intactes, chaque export prolongeant le précédent, réponses égales au rejeu du journal) ;
  - chaîne complète sur données synthétiques (`chaine_complete.spec.ts`, préparée par `outils/generer_chaine_complete.py`) : préparation, paquets, exports simulés de L1 et de L2 avec des discordances, `discordances.py` ; puis séance de consensus complète dans le navigateur, avec ses exports, vérification par `chaine.py`, `lever_aveugle.py` en deux lancements (verrou, commit, fusion), et contrôle que chaque segment discordant a sa réponse CONS dans `consensus_phaseX.csv` ;
  - parcours à la souris seule, puis au clavier seul, en AZERTY et en QWERTY ;
  - sens du temps (`frise.spec.ts`, et `affichage.test.ts` côté unitaire) : la frise suit la navigation dans le bon sens, en pages de 10 et de 30 s, et un clic ouvre la page de l'instant visé ; un paquet à dents de scie sur T3 (`generer_paquet_demo.py --dents-de-scie`) vérifie que le tracé monte de gauche à droite et que sa première chute tombe sous le marqueur, à 40 s du début de la fenêtre ;
  - verrouillage après inactivité ;
  - mode consensus.
- **Interopérabilité du chiffrement** : un paquet produit par Python se déchiffre dans le navigateur, et un mauvais mot de passe est refusé proprement.
- **Aucun réseau** : pendant tout le parcours, aucune requête ne sort de l'origine du site (Playwright surveille le réseau).
- **Aveugle** : des paquets construits par le vrai chemin de préparation, à partir de la base synthétique (`outils/generer_paquet_aveugle.py`), contiennent vrais segments de plusieurs types, fantômes, doublons et ancres. Les tests vérifient que rien ne permet de les distinguer :
  - côté paquets (`tests/test_aveugle.py`) : tous les blocs chiffrés ont la même taille ; les identifiants ont tous le même format, les blocs sont rangés au hasard et l'index les liste triés ; aucune colonne de la clé secrète n'apparaît dans l'en-tête, l'index ou les métadonnées des segments ; la géométrie des segments (`fs`, `i_t0`, `n_utile`, `n_total`) est la même pour tous ;
  - côté application (`web/tests/navigateur/aveugle.spec.ts`, chaque paquet lu en entier) : le DOM (textes, attributs, classes, `data-*`, titres) est identique d'une présentation à l'autre, à contexte public égal ; le dessin (marqueur, frise, axe) et les bornes de navigation sont strictement identiques pour toutes les présentations, que la durée de stimulation de la clé soit nulle ou positive ; IndexedDB, localStorage, sessionStorage, journal, exports et console ne contiennent aucune clé ni valeur de la clé secrète, et la structure des entrées ne varie pas selon la catégorie.
  - Le test échoue dès qu'un champ de catégorie ou de type apparaît quelque part ; il a été éprouvé en injectant de telles fuites.

## 10. Technique

- **Préparation et suivi** : Python 3.11, avec `mne`, `numpy`, `scipy`, `pandas`, `pyyaml` et `cryptography`, en versions figées.
- **Web** : TypeScript, Vite, Canvas 2D, Web Crypto et IndexedDB. Pas de framework lourd. Toutes les dépendances sont incluses dans le build.
- **Navigateurs** : Chrome ou Edge récents, Firefox récent ; Safari en bonus. Écran de 22 pouces ou plus de préférence ; zoom libre, mais l'outil fait refaire la calibration à chaque changement de zoom.
- **Solution de repli** si GitHub Pages est bloqué sur un poste du CHU : une archive `site_vX.Y.zip` du même build, qui s'ouvre localement (à tester).

## 11. Jalons et livrables

1. **J1** : dépôt, `.gitignore`, garde-fous, CI, générateur synthétique.
2. **J2** : `preparer_segments.py`, avec `--verifier`, le tirage, l'extraction et le rapport, testé sur les données synthétiques.
3. **J3** : format `.relec` et son test d'interopérabilité.
4. **J4** : l'application web : écran, cotation, journal, export, import, consensus.
5. **J5** : `suivi.py`, `discordances.py` et `lever_aveugle.py`.
6. **J6** : déploiement Pages d'une version d'essai `v1.0-rc1`, testée par les relecteurs, puis de `v1.0`, avec le paquet démo, le guide du relecteur (`web/public/guide_relecteur.html`, publié aussi en PDF de 2 pages, `guide_relecteur.pdf` : accès, chargement du paquet, calibration, lecture, raccourcis, pauses, envoi des exports, problèmes) et le guide de l'investigateur (`docs/guide_investigateur.md` : procédure de Grégoire, pas à pas).

Claude Code s'arrête à la fin de chaque jalon pour faire valider.

## 12. Ce que l'application ne doit pas faire

- Afficher ou stocker une annotation, une heure, un code RC, PT ou NEU, un nom de fichier, le type de stimulation, la nature vraie ou fantôme, la position dans l'enregistrement, ou un score.
- Envoyer quoi que ce soit sur le réseau, ou charger une ressource tierce.
- Stocker un signal en clair dans le navigateur.
- Permettre de modifier une ancienne réponse, sauf `Ctrl+Z` sur la dernière.
- Montrer les réponses de l'autre lecteur, y compris en mode consensus.

---

## Annexe A : consignes aux relecteurs (affichées dans l'application ; texte validé le 21/12/2026)

- **Ce que vous voyez.** Chaque segment est centré soit sur une stimulation (appel du prénom, claquement de mains ou stimulation nociceptive), soit sur un **instant sans stimulation**. Vous ne savez ni lequel, ni le type. Ne cherchez pas à le deviner : jugez le tracé.
- **Réactivité** (terminologie ACNS 2021) : une modification de l'activité **cérébrale** de fond après la stimulation, en fréquence ou en amplitude, y compris une atténuation. Les artefacts seuls (muscle, mouvement, clignement) ne sont **pas** une réactivité : cochez « Artefact ».
- **Ce que l'on compare** : les 40 s qui précèdent le marqueur et les 40 s qui le suivent. Le marqueur indique le début de la stimulation, qui peut durer plusieurs secondes : une réponse peut apparaître pendant ou après elle. Parcourez les 80 s du segment avant de répondre. Les montages longitudinal et transverse sont sur la même page.
- **Réglages.** Vous pouvez changer la sensibilité, la longueur de page et les filtres ; ces réglages restent en place d'un segment à l'autre.
- **Réponses** : *oui*, *non* ou *ininterprétable* (tracé trop artefacté ou de qualité insuffisante pour juger). Si le tracé est interprétable mais que vous hésitez, choisissez la réponse la plus probable.
- **Types, si oui** (plusieurs possibles) :
  - *accélération du rythme de base* : apparition ou augmentation de rythmes plus rapides, ou diminution des ondes lentes, avec ou sans atténuation d'amplitude ;
  - *ralentissement* : augmentation des ondes lentes δ–θ ou de leur amplitude (réactivité dite paradoxale) ;
  - *SIRPIDs* : décharges rythmiques, périodiques ou d'allure critique induites par la stimulation ;
  - *autre* : à décrire en quelques mots.
- **Artefact** : cochez dès qu'un artefact gêne ou accompagne la lecture après la stimulation, quelle que soit votre réponse.
- **Rythme** : pas de limite de temps ; comptez 30 à 60 s par segment. Faites une pause entre les blocs, et pas plus de 3 blocs par jour de préférence. Envoyez le fichier d'export à la fin de chaque bloc.
- **Indépendance** : n'échangez pas sur les segments avec l'autre relecteur avant la séance de consensus, sauf sur l'entraînement.
- **Le mot de passe** ne s'écrit nulle part et ne s'envoie pas par le même canal que le paquet.

## Annexes B et C : effectifs, temps et plan d'analyse

Tenus **hors du dépôt**, dans le protocole daté, jusqu'à la levée d'aveugle. Leur empreinte SHA-256 est committée dans `engagements/` avant la première lecture.

## Annexe D : `config_lecture.yaml` (versionné ; ni graine, ni paramètre du tirage)

```yaml
ecart_min_doublon_blocs: 3
ecart_min_meme_eeg_positions: 5
fenetre_affichee_s: [-40, 40]      # relative au début de la stimulation ; jugement sur toute la fenêtre
marge_filtre_s: 5
fs_cible_Hz: 256
quantification: {type: int16, resolution_max_uV: 0.1}
page_s: {defaut: 20, alternatives: [10, 30]}
largeur_trace_min_mm: 300          # largeur physique du tracé (calibrée) sous laquelle un bandeau avertit
sensibilite_uV_par_mm: {defaut: 10, affichee: true, paliers: [3, 5, 7, 10, 15, 20, 30, 50, 70, 100], ecg_defaut: 100}
filtres: {passe_haut_Hz: 0.5, passe_bas_Hz: 70, coupe_bande_Hz: 50, ordre: 2, phase_nulle: true}
montages_meme_page: [longitudinal_8, transverse_5, ecg]   # de haut en bas
reponses: [oui, non, ininterpretable]
types_si_oui: [acceleration_rythme_de_base, ralentissement, sirpids, autre_texte_libre]
case_artefact: true
chiffrement: {algorithme: AES-256-GCM, kdf: PBKDF2-SHA256, iterations: 600000, sel_octets: 16, iv_octets: 12}
verrouillage_inactivite_min: 15
inactivite_max_comptee_s: 180
```

## Annexe E : `.gitignore` (premier commit)

```gitignore
# Données : jamais dans le dépôt
*.edf
*.EDF
*.bdf
*.fif
*.h5
*.hdf5
*.npz
*.npy
*.mat
*.csv
*.xlsx
*.xls
*.relec
*.db
*.sqlite
export_*.json
releve_*.csv
consensus_*.csv
# Dossiers et fichiers locaux
config_local.yaml
relecture_secret/
donnees/
resultats/
prep_secret/
**/graine*.txt
**/mots_de_passe*
# Outils
node_modules/
dist/
.venv/
__pycache__/
.pytest_cache/
playwright-report/
test-results/
```
