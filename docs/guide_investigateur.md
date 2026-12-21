# Guide de l'investigateur

Procédure pas à pas, de l'installation à la levée d'aveugle, pour Grégoire.
Elle complète `CAHIER_DES_CHARGES.md`, qui fait foi.

Toutes les commandes sont données pour **Windows** (invite de commandes `cmd`),
depuis le dossier du dépôt, avec l'environnement Python `.venv` du dépôt.
`D:\relecture_secret` désigne le dossier secret ; remplacez-le par le chemin
réel de `config_local.yaml`.

> **Rappels permanents**
>
> - Rien du dossier secret, des EDF ou des sorties du pipeline n'entre dans le
>   dépôt, ni dans GitHub (issues, pull requests, Actions). Le hook `pre-commit`
>   et la CI le vérifient : ne les contournez jamais (ni `--no-verify`, ni
>   `git add -f`).
> - Les paramètres du tirage ne s'écrivent que dans `config_local.yaml`, qui
>   n'est pas versionné.
> - Un mot de passe ne voyage jamais par le même canal que son paquet.
> - Les scripts n'affichent en console ni code patient, ni date, ni mot de
>   passe. Vous pouvez coller leur sortie pour demander de l'aide, sauf celle
>   de `lever_aveugle.py` après la fusion, et sauf les fichiers du dossier
>   secret.

## Sommaire

1. [Installation](#1-installation)
2. [Répétition sur données synthétiques](#2-répétition-sur-données-synthétiques)
3. [Engagement du protocole](#3-engagement-du-protocole)
4. [Vérification des entrées](#4-vérification-des-entrées)
5. [Préparation : tirage et extraction](#5-préparation--tirage-et-extraction)
6. [Version de l'application et déploiement](#6-version-de-lapplication-et-déploiement)
7. [Construction définitive des paquets](#7-construction-définitive-des-paquets)
8. [Engagements et commit](#8-engagements-et-commit)
9. [Envoi des paquets et des mots de passe](#9-envoi-des-paquets-et-des-mots-de-passe)
10. [Suivi de la lecture](#10-suivi-de-la-lecture)
11. [Discordances et séance de consensus](#11-discordances-et-séance-de-consensus)
12. [Verrou et levée d'aveugle](#12-verrou-et-levée-daveugle)
13. [Phase 2](#13-phase-2)
14. [Dépannage](#14-dépannage)

---

## 1. Installation

Une fois par ordinateur de préparation. Il faut Git, et Python 3.11 (python.org ;
cochez « py launcher »). Node n'est utile que pour développer l'application.

```bat
git clone https://github.com/g-cane/relecture-reactivite-eeg.git
cd relecture-reactivite-eeg
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\pre-commit install
```

La dernière commande installe les hooks de commit et de push. Elle est à refaire
pour chaque nouveau clone.

Créez ensuite la configuration locale, qui ne sera jamais versionnée :

```bat
copy config_local.exemple.yaml config_local.yaml
notepad config_local.yaml
```

Renseignez :

- `dossier_edf`, `racine_pipeline` et `dossier_secret` (chemins absolus,
  **hors du dépôt**). Le dossier secret n'est ni dans un cloud grand public, ni
  partagé ; une copie est rangée sur le stockage sécurisé du CHU ;
- les paramètres du tirage des deux phases, de la taille de bloc et de
  l'entraînement, **avec les valeurs du protocole**.

Vérification :

```bat
git status --short
```

`config_local.yaml` ne doit **pas** apparaître (il est ignoré par git).

**Liste de contrôle**

- [ ] `.venv` créé, dépendances installées sans erreur.
- [ ] Hooks installés (`pre-commit install`).
- [ ] `config_local.yaml` rempli, absent de `git status`.
- [ ] Dossier secret hors du dépôt, hors cloud grand public.

## 2. Répétition sur données synthétiques

Facultatif mais conseillé avant la première vraie préparation : toute la chaîne
sur une base synthétique, dans un dossier hors du dépôt.

```bat
.venv\Scripts\python preparation\generer_base_synthetique.py D:\essai\base --graine 1
.venv\Scripts\python preparation\preparer_segments.py --config D:\essai\base\config_local.yaml --verifier
.venv\Scripts\python preparation\preparer_segments.py --config D:\essai\base\config_local.yaml --dossier-engagements D:\essai\engagements
.venv\Scripts\python preparation\construire_paquets.py --config D:\essai\base\config_local.yaml --dossier-engagements D:\essai\engagements
```

Avec `--dossier-engagements` hors du dépôt, la répétition ne touche pas à
`engagements\` (vérifiez avec `git status --short`). Les paquets synthétiques
s'ouvrent sur le site comme les vrais.

## 3. Engagement du protocole

Avant la première lecture, puis à chaque amendement. Le PDF reste **hors du
dépôt** ; seuls sa version et son SHA-256 s'affichent.

```bat
.venv\Scripts\python preparation\engager_protocole.py D:\protocole\protocole_v1.0.pdf --version 1.0
git add engagements\protocole.json
git commit -m "Engagement du protocole 1.0"
git push
```

Une version déjà engagée est refusée ; un amendement prend la version suivante
(`--version 1.1`). Le fichier est en ajout seul : aucune entrée ne se modifie.

## 4. Vérification des entrées

```bat
.venv\Scripts\python preparation\preparer_segments.py --verifier
```

La sortie est sûre : noms de colonnes, effectifs, noms de voies, fréquences
d'échantillonnage. Ni code patient, ni date, ni nom de fichier. La section 5
contrôle les paramètres du tirage sans afficher leurs valeurs et liste toutes
les erreurs d'un coup. C'est la seule sortie à transmettre pour demander de
l'aide sur les vraies données.

Codes de sortie : 0 conforme ; 1 contrôle non conforme ; 2 configuration
illisible ou incomplète.

## 5. Préparation : tirage et extraction

```bat
.venv\Scripts\python preparation\preparer_segments.py
```

- Au premier lancement, la graine (128 bits) et le sel d'engagement sont créés
  dans le dossier secret. **Ne les supprimez jamais.**
- Un second lancement est refusé sans `--forcer`. N'utilisez `--forcer` que si
  aucun engagement de phase n'a encore été committé : il refait le tirage.
- Si tous les contrôles sont conformes, `engagements\phase1.json` et
  `phase2.json` sont écrits dans le dépôt (empreintes seulement). Ne les
  committez pas encore (section 8).

Lisez `rapport_preparation.md` dans le dossier secret.

**Liste de contrôle du rapport (avant toute distribution)**

- [ ] Effectifs par phase, catégorie, EEG et patient conformes au protocole.
- [ ] Exclusions et motifs plausibles (bords d'enregistrement, voies manquantes).
- [ ] Voisinage et annotations : parts comparables entre vrais segments et
      fantômes.
- [ ] Composition de chaque bloc, écarts entre les deux présentations d'un
      doublon.
- [ ] Distribution de `q` de l'échantillon comparable à celle des éligibles.
- [ ] Voies plates : aucune surprise.

## 6. Version de l'application et déploiement

Le site est publié par GitHub Pages, **une adresse par version** :
`https://g-cane.github.io/relecture-reactivite-eeg/<tag>/`. Une version publiée
ne change plus ; une correction donne un nouveau tag.

**Réglages du dépôt (une fois)**, sur GitHub :

- *Settings → Pages → Build and deployment → Source* : **GitHub Actions**.
- *Settings → Environments → github-pages → Deployment branches and tags* :
  ajoutez une règle pour les tags `v*` (sinon le déploiement d'un tag est
  refusé).

**Publier une version** (exemple : `v1.0`) :

1. La version de `web\package.json` doit correspondre au tag (`v1.0` → `1.0.0` ;
   `v1.0-rc1` → `1.0.0-rc1`). Le workflow refuse un écart.
2. Les tests de la CI sont verts sur le commit à taguer.
3. Créez et poussez le tag :

   ```bat
   git tag v1.0
   git push origin v1.0
   ```

4. *Actions → Pages* : le run doit être vert (construction de toutes les
   versions, puis déploiement).

**Vérifier la version publiée**

- [ ] `https://g-cane.github.io/relecture-reactivite-eeg/v1.0/` s'ouvre.
- [ ] En bas de l'accueil : `Version 1.0.0 (xxxxxxx)`, et `xxxxxxx` est le début
      de `git rev-parse v1.0`.
- [ ] « Essayer avec le paquet de démonstration » ouvre la démo jusqu'à l'écran
      de lecture.
- [ ] Le lien « Guide du relecteur » s'ouvre ; le PDF est à
      `…/v1.0/guide_relecteur.pdf`.
- [ ] Dans les outils de développement (F12, onglet Réseau) : aucune requête
      vers un autre domaine.

Si Pages est bloqué sur un poste du CHU, prévenez-moi : la solution de repli
(§ 10) reste à mettre au point.

## 7. Construction définitive des paquets

Chaque paquet enregistre la version d'application qu'il attend : celle de
`web\package.json` au moment de la construction. Construisez donc les paquets
**après** le tag de la version finale, depuis un dépôt à cette version :

```bat
git pull
findstr /c:"\"version\"" web\package.json
```

La ligne doit afficher la version publiée (par exemple `"version": "1.0.0"`).

```bat
.venv\Scripts\python preparation\construire_paquets.py
```

- Le script vérifie d'abord que la clé, les plans et les caches ont les SHA-256
  du journal de préparation et des engagements ; il refuse en cas d'écart.
- Il écrit `paquets\*.relec` (les deux phases), `mots_de_passe.txt` et
  `journal_paquets.txt` dans le dossier secret, et ajoute les SHA-256 des
  paquets aux engagements. **Aucun mot de passe ne s'affiche.**
- Si des paquets d'essai existent déjà (par exemple construits pour une version
  candidate), relancez avec `--forcer` : nouveaux paquets, **nouveaux mots de
  passe**. Les anciens paquets ne doivent plus circuler.

Codes de sortie : 0 conforme ; 1 contrôles non conformes (aucun paquet
conservé) ; 2 entrées absentes ou modifiées.

**Liste de contrôle**

- [ ] `journal_paquets.txt` : « déchiffrement d'essai et contrôles :
      conformes », version d'application attendue = version publiée.
- [ ] Taille des paquets : de l'ordre de quelques centaines de Mo chacun.

## 8. Engagements et commit

Les engagements des **deux phases** se committent **ensemble, une seule fois**,
**avant** la distribution des paquets de phase 1.

```bat
git status --short
git add engagements\phase1.json engagements\phase2.json
git commit -m "Engagements des phases 1 et 2"
git push
```

Le hook vérifie que ces fichiers ne contiennent que des empreintes. Vérifiez
ensuite sur GitHub que le commit est visible : son horodatage date
l'engagement.

**Liste de contrôle**

- [ ] `git status` ne montre rien d'autre à committer qu'`engagements\`.
- [ ] Commit poussé, CI « Garde-fous » verte.
- [ ] Aucun paquet distribué avant ce commit.

## 9. Envoi des paquets et des mots de passe

Pour chaque relecteur (L1, L2), en phase 1 :

1. **Le paquet** `paquet_L1_phase1.relec` (ou L2), par le partage sécurisé du
   CHU ou sur une clé USB chiffrée. Jamais par GitHub, ni par un cloud grand
   public, ni par messagerie externe.
2. **Le mot de passe** correspondant (ligne du paquet dans
   `mots_de_passe.txt`), par un **autre canal** : en personne ou par
   téléphone. Ne le recopiez dans aucun courriel.
3. **L'adresse versionnée** (`…/v1.0/`) et le guide du relecteur
   (`…/v1.0/guide_relecteur.pdf`), par messagerie du CHU.

Notez dans le dossier secret quel neurologue est L1 et lequel est L2.

**Liste de contrôle**

- [ ] Chaque relecteur a reçu **son** paquet et **son** mot de passe, par deux
      canaux différents.
- [ ] Les paquets de phase 2 restent dans le dossier secret.
- [ ] Les relecteurs savent envoyer leurs exports par la messagerie du CHU.

## 10. Suivi de la lecture

Rangez les exports reçus dans un dossier **hors du dépôt** (sous-dossiers
permis), par exemple `D:\relecture_secret\exports`, sans les renommer ni les
modifier.

```bat
.venv\Scripts\python suivi\suivi.py D:\relecture_secret\exports
```

La page `suivi_progression.html`, écrite dans le dossier des exports, donne par
lecteur : blocs faits, dernière activité, temps médian par segment, répartition
des réponses (sans levée d'aveugle), part d'artefacts, et le contrôle
d'intégrité. Elle n'utilise pas la clé.

Elle donne aussi, par lecteur, la **portion de la fenêtre réellement affichée**,
reconstituée depuis le journal (`suivi\portion.py`) :

- la part des réponses pour lesquelles au moins 39 s des 40 s qui suivent le
  marqueur ont été affichées ;
- la liste des réponses validées avec moins de 30 s affichées après le marqueur
  (bloc et rang), aussi écrite dans la console.

Une réponse de la liste n'est pas une erreur : rien n'impose une durée de
lecture dans l'application. C'est un signal pour en reparler avec le relecteur,
sans lui donner aucune information sur les segments. Pour le détail d'un export,
rang par rang :

```bat
.venv\Scripts\python suivi\portion.py D:\relecture_secret\exports\export_L1_phase1_bloc03_20270115-1012.json
```

Le temps actif d'une réponse (`duree_active_ms`) cumule toutes les sessions où
la présentation a été affichée (fermeture puis reprise du navigateur) ;
`n_sessions` en donne le nombre.

Codes de sortie : 0 tout est intègre ; 1 au moins une lecture n'est pas
intègre (voir la page) ; 2 erreur (dossier introuvable, sortie demandée dans le
dépôt…).

Pour vérifier un export isolé :

```bat
.venv\Scripts\python suivi\chaine.py D:\relecture_secret\exports\export_L1_phase1_bloc03_20270115-1012.json
```

## 11. Discordances et séance de consensus

Quand L1 et L2 ont **tous deux fini** la phase :

```bat
.venv\Scripts\python suivi\discordances.py --phase 1 D:\relecture_secret\exports
```

- Les exports sont reconnus par le SHA-256 de leur paquet engagé ; ils doivent
  être intègres et complets, sinon refus.
- Le script retient les segments dont les **premières** présentations divergent,
  sans lire la clé, et écrit dans le dossier secret
  `paquets\paquet_CONS_phase1.relec`, `plan_CONS_phase1.csv`,
  `journal_consensus_phase1.txt`, et une ligne de mot de passe dans
  `mots_de_passe.txt` (rien en console).
- Pas d'écrasement sans `--forcer`.

**Séance de consensus** : les deux relecteurs ensemble, devant le même écran,
sur l'adresse versionnée. Ouvrir `paquet_CONS_phase1.relec` avec son mot de
passe ; le profil demande seulement leurs deux initiales. Les réponses
individuelles n'apparaissent nulle part. Les exports CONS arrivent comme les
autres, en fin de bloc ; rangez-les dans le même dossier.

Si `plan_CONS_phase1.csv` est vide (aucune discordance), il n'y a pas de séance.

## 12. Verrou et levée d'aveugle

Quand le consensus est fini (ou s'il n'y en a pas), **deux lancements** de la
même commande :

```bat
.venv\Scripts\python suivi\lever_aveugle.py --phase 1 D:\relecture_secret\exports
```

**Premier lancement** : il vérifie toutes les chaînes et écrit
`engagements\verrou_phase1.json` (empreintes des exports finaux et des
paquets), puis s'arrête. Committez-le **avant** la fusion :

```bat
git add engagements\verrou_phase1.json
git commit -m "Verrou de la phase 1"
git push
```

**Second lancement** (même commande) : il vérifie que le verrou est committé à
l'identique et correspond toujours aux exports, puis écrit dans le dossier
secret `releve_phase1.csv`, `releve_long_phase1.csv`, `consensus_phase1.csv` et
`journal_levee_phase1.txt`. Les relevés portent, pour chaque réponse,
`n_sessions`, `vu_avant_s` et `vu_apres_s` (secondes de [−40 ; 0[ et de [0 ; 40]
réellement affichées), et `mm_par_s_final` (base de temps à la validation, en
mm/s ; vide avant la version 1.0.0-rc4). Pour les exports d'avant la version 1.0.0-rc3, ces
secondes sont déduites des règles de navigation, et `n_sessions` est vide.

- Il refuse tant que L1, L2 et CONS ne sont pas complets, sauf avec
  `--partiel`, ce qui est consigné dans le journal de levée. Une chaîne non
  intègre est refusée même en partiel.
- **Ne collez nulle part** la sortie ou les fichiers de la levée : ils
  contiennent la clé.

**Liste de contrôle**

- [ ] Verrou committé et poussé avant le second lancement.
- [ ] `consensus_phase1.csv` : chaque segment a une réponse finale ; origine
      « accord » ou « consensus » (« manquante » seulement en partiel).
- [ ] Copie des sorties sur le stockage sécurisé du CHU.

## 13. Phase 2

Les paquets de phase 2 ont été construits et engagés avec ceux de la phase 1
(sections 7 et 8) : **ne relancez ni la préparation ni la construction**.

1. Au moment prévu par le protocole, envoyez `paquet_L1_phase2.relec` et
   `paquet_L2_phase2.relec`, et leurs mots de passe, comme en section 9.
2. Suivi, discordances, consensus et levée : mêmes commandes avec
   `--phase 2`. Les segments déjà présents en phase 1 sont écartés du
   consensus de phase 2.
3. Après la levée d'aveugle de la phase 2 : publiez la graine et le sel
   d'engagement (`graine.txt`, `sel_engagement.txt`), qui permettent de
   vérifier l'engagement de la graine.

## 14. Dépannage

| Situation | Que faire |
|---|---|
| **Mot de passe perdu** par un relecteur | Relisez-le dans `mots_de_passe.txt` (dossier secret) et retransmettez-le par téléphone ou en personne. Ne reconstruisez pas les paquets : de nouveaux paquets changeraient les empreintes engagées. |
| **Changement d'ordinateur** ou de navigateur | Le relecteur ouvre l'adresse versionnée sur le nouveau poste, déplie « Reprendre sur un autre ordinateur ou un autre navigateur », choisit son **dernier export**, puis ouvre le paquet. La lecture reprend là où l'export s'arrête. |
| **Données du navigateur effacées** | Même procédure, avec le dernier export. Sans aucun export, la lecture repart du début : notez l'incident, et ne mélangez pas les exports des deux lectures (le suivi signalera une chaîne qui ne prolonge pas la précédente). |
| **Export introuvable** | Le relecteur cherche `export_` dans *Téléchargements* ; sinon « Télécharger à nouveau » (écran de fin de bloc) ou le bouton « Exporter ». Un export est cumulatif : le dernier suffit. |
| **Export modifié ou incomplet** | `suivi.py` le signale (code 1). Demandez un nouvel export au relecteur (« Exporter ») ; n'éditez jamais un export. |
| **Écart de version** (avertissement à l'ouverture) | Le relecteur n'est pas sur l'adresse versionnée prévue, ou les paquets ont été construits pour une autre version. Vérifiez l'adresse ; si les paquets ne sont pas encore lus, reconstruisez-les à la bonne version (section 7) **avant** le commit des engagements. L'écart est consigné dans le journal. |
| **« Ce paquet est déjà ouvert dans un autre onglet »** | Fermer l'autre onglet. |
| **Bandeau « Zone de tracé étroite »**, tracé tassé (« comme un myogramme ») | Le tracé mesure moins de 300 mm de large (`largeur_trace_min_mm`), d'après la calibration : le bandeau donne sa largeur et la base de temps en cours. Faites utiliser un écran plus grand (22 pouces ou plus), sinon maximiser la fenêtre ; réduire le zoom fait gagner un peu de place, au prix d'une nouvelle calibration. La largeur du tracé (px et dixièmes de mm) et la base de temps sont journalisées (`affichage`, `longueur_page`, `bandeau_largeur`), et la base de temps finale est dans chaque réponse. |
| **Bandeau « Votre navigateur peut effacer vos réponses »** | Le navigateur a refusé le stockage persistant (vu avec Opera). La lecture continue ; l'application le redemande à chaque fin de bloc et retire le bandeau dès qu'il est accordé. Insistez pour que le relecteur envoie l'export de chaque bloc, et conseillez Chrome ou Edge. |
| **Verrou refusé** au second lancement | Le verrou n'est pas committé, ou un export a changé depuis. Ne modifiez pas le verrou : relancez le premier lancement après avoir compris l'écart. |
| **Le hook refuse un commit** | Le message indique le chemin et la règle. Retirez le fichier fautif de l'index (`git restore --staged <fichier>`) ; ne contournez jamais le hook. |
