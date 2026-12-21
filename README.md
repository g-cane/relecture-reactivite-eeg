# relecture-reactivite-eeg

Application web statique et scripts Python pour la **relecture à l'aveugle de la
réactivité EEG** (cohorte PRONOSTICLINIC). La spécification est dans
[`CAHIER_DES_CHARGES.md`](CAHIER_DES_CHARGES.md) et les règles du dépôt dans
[`CLAUDE.md`](CLAUDE.md).

**Ce dépôt ne contient que du code.** Aucune donnée patient, même chiffrée, ni
aucun paramètre du tirage. Les tests tournent sur des données synthétiques
générées à la volée.

## Arborescence

```
.gitignore, .pre-commit-config.yaml   garde-fous anti-données
config_lecture.yaml                   réglages de lecture (annexe D)
config_local.exemple.yaml             modèle de configuration locale (sans valeurs)
outils/                               verifier_absence_donnees.py (hook et CI)
preparation/                          generer_base_synthetique.py (puis préparation, J2)
suivi/                                chaine.py, suivi.py, portion.py, discordances.py, lever_aveugle.py
web/                                  application (TypeScript + Vite)
tests/                                pytest ; données synthétiques générées à la volée
engagements/                          empreintes SHA-256 seulement
docs/                                 guide de l'investigateur
.github/workflows/                    garde-fous (+ gitleaks), tests, publication Pages
```

## Installation pour le développement

Python 3.11 et Node 22.

```bash
python -m venv .venv
```
```bash
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
```
(sous Windows : `.venv\Scripts\pip ...`)

Installer **une fois par clone** les hooks de commit et de push :

```bash
.venv/bin/pre-commit install
```

Ne jamais les contourner : ni `--no-verify`, ni `git add -f`. La CI refait les
mêmes contrôles sur tout l'historique.

## Vérifications

```bash
.venv/bin/pre-commit run --all-files
```
```bash
.venv/bin/python -m pytest
```
```bash
cd web && npm ci && npm run typecheck && npm test && npm run build
```

Les tests web lancent Python pour générer un paquet `.relec` synthétique et une
chaîne d'empreintes dans des dossiers temporaires, hors du dépôt
(`outils/generer_paquet_interop.py`, `outils/generer_chaine_test.py`), puis pour
revérifier les chaînes et les exports produits par l'application
(`suivi/chaine.py`). Ils prennent l'interpréteur de la variable `PYTHON`, sinon
celui de `.venv`.

Tests dans de vrais navigateurs (Playwright ; la CI couvre Chromium, Firefox et
WebKit) :

```bash
cd web && npx playwright test --project=chromium
```

Le test d'aveugle (`aveugle.spec.ts`, et `tests/test_aveugle.py` côté Python)
construit ses paquets par le vrai chemin de préparation, à partir de la base
synthétique, dans un dossier temporaire (`outils/generer_paquet_aveugle.py`).

Ces tests tournent sur le site construit (`vite build` puis `vite preview`), tel
qu'il sera publié, CSP comprise. La construction du site (`vite build`) génère
aussi `paquet_demo.relec`, synthétique, avec `outils/generer_paquet_demo.py`, dans
un dossier temporaire ; il n'est jamais versionné. Le serveur de développement le
sert de la même façon. Pour produire des captures de l'écran de lecture
sur le paquet démo synthétique (dossier hors du dépôt) :

```bash
cd web && CAPTURES=/chemin/hors/depot npx playwright test --project=chromium captures
```

Vérifier l'intégrité d'un export (chaîne d'empreintes, empreinte de tête,
nombre d'entrées, réponses rejouées à partir du journal) ; avec plusieurs
exports d'un même lecteur, le script vérifie aussi que chacun prolonge le
précédent :

```bash
.venv/bin/python suivi/chaine.py export_L1_phase1_bloc03_20270115-1012.json
```

Les coefficients des filtres d'affichage (`web/src/signal/filtres_sos.json`) sont
calculés par scipy ; après une modification des réglages proposés :

```bash
.venv/bin/python outils/generer_filtres_sos.py
```

## Base synthétique

Pour essayer les scripts sans aucune donnée réelle (dossier **hors du dépôt**,
vide ou inexistant) :

```bash
.venv/bin/python preparation/generer_base_synthetique.py /chemin/hors/depot/base --graine 1
```

Elle contient des EDF synthétiques, les tables du pipeline avec les colonnes
attendues, un `config_local.yaml` de test (paramètres arbitraires) et la vérité
de terrain du générateur.

## Engagement du protocole

Avant la première lecture, puis à chaque amendement, depuis un PDF rangé
**hors du dépôt** (il n'est pas copié ; seuls la version et le SHA-256
s'affichent) :

```bash
.venv/bin/python preparation/engager_protocole.py /chemin/hors/depot/protocole_v1.0.pdf --version 1.0
```

Committer ensuite `engagements/protocole.json`. Une version déjà engagée est
refusée ; un amendement prend la version suivante (`--version 1.1`).

## Préparation des segments et des paquets (jalons J2 et J3)

Tout se fait sur la machine de Grégoire ; les sorties vont dans le dossier
secret indiqué par `config_local.yaml` (hors du dépôt).

1. Vérifier les entrées (sortie sûre : noms de colonnes, effectifs, noms de
   voies, fréquences ; aucun code, aucune date, aucun nom de fichier) :

   ```bash
   .venv/bin/python preparation/preparer_segments.py --verifier
   ```

   La section 5 contrôle les paramètres du tirage de `config_local.yaml`, sans
   afficher leurs valeurs, et liste toutes les erreurs d'un coup.

2. Tirer, extraire et contrôler :

   ```bash
   .venv/bin/python preparation/preparer_segments.py
   ```

   Une graine de 128 bits est créée dans le dossier secret au premier
   lancement. Un second lancement est refusé sans `--forcer`. Si tous les
   contrôles sont conformes, `engagements/phase1.json` et `phase2.json` sont
   écrits (empreintes seulement) : relire `rapport_preparation.md` dans le
   dossier secret.

3. Construire les paquets chiffrés des deux phases (aucun nouveau tirage) :

   ```bash
   .venv/bin/python preparation/construire_paquets.py
   ```

   Le script vérifie d'abord que la clé, les plans et les caches ont les
   SHA-256 du journal de préparation et des engagements, et refuse en cas
   d'écart. Il écrit `paquets/*.relec`, `mots_de_passe.txt` et
   `journal_paquets.txt` dans le dossier secret, puis ajoute les SHA-256 des
   paquets à `engagements/`. Aucun mot de passe ne s'affiche en console. Un
   second lancement est refusé sans `--forcer`.

4. Committer `engagements/` (les deux phases ensemble, une seule fois) avant
   de distribuer les paquets de phase 1.

Sur la base synthétique, ajouter `--config /chemin/hors/depot/base/config_local.yaml`.

## Suivi, consensus et levée d'aveugle (jalon J5)

Les exports reçus des relecteurs sont rangés dans un dossier hors du dépôt
(sous-dossiers permis). Les trois scripts vérifient d'abord chaque export avec
`suivi/chaine.py` : chaîne, tête, nombre d'entrées, rejeu, et chaque export
prolongeant le précédent.

1. Progression, sans la clé (page `suivi_progression.html`, écrite dans le
   dossier des exports), avec la portion de la fenêtre réellement affichée
   (`suivi/portion.py`) :

   ```bash
   .venv/bin/python suivi/suivi.py /chemin/des/exports
   ```

2. Discordances et paquet de consensus, quand L1 et L2 ont fini une phase :

   ```bash
   .venv/bin/python suivi/discordances.py --phase 1 /chemin/des/exports
   ```

   Les exports sont reconnus par le SHA-256 de leur paquet, tel qu'engagé. Le
   script retient les segments dont les premières présentations divergent, sans
   lire la clé, et écrit `paquets/paquet_CONS_phase1.relec`,
   `plan_CONS_phase1.csv` et `journal_consensus_phase1.txt` dans le dossier
   secret. Le mot de passe est ajouté à `mots_de_passe.txt`, jamais affiché.

3. Levée d'aveugle, quand le consensus est fini, en deux lancements de la même
   commande :

   ```bash
   .venv/bin/python suivi/lever_aveugle.py --phase 1 /chemin/des/exports
   ```

   Le premier écrit `engagements/verrou_phase1.json` (empreintes des exports
   finaux) et s'arrête : le committer. Le second vérifie que le verrou est
   committé à l'identique et correspond aux exports, puis écrit
   `releve_phase1.csv`, `releve_long_phase1.csv`, `consensus_phase1.csv` et
   `journal_levee_phase1.txt`
   dans le dossier secret. `--partiel` accepte des lectures incomplètes ;
   c'est consigné dans le journal de levée.

## Guides et publication (jalon J6)

- **Guide de l'investigateur** : [`docs/guide_investigateur.md`](docs/guide_investigateur.md),
  la procédure complète, de l'installation à la levée d'aveugle.
- **Guide du relecteur** : `web/public/guide_relecteur.html`, publié avec le site et
  lié depuis l'écran d'ouverture. Sa version PDF (2 pages A4) est produite après le
  build ; le script échoue si le guide ne tient pas sur exactement 2 pages :

  ```bash
  cd web && npm run build && npm run guide
  ```

- **Site** : GitHub Pages publie une copie figée de l'application par tag `v*`, à
  l'adresse `https://g-cane.github.io/relecture-reactivite-eeg/<tag>/`. Le workflow
  `pages.yml` (sur un tag poussé, ou à la main) lance `outils/construire_site.py`,
  qui construit chaque tag dans un `git worktree` temporaire et vérifie que la
  version de `web/package.json` correspond au tag (`v1.0-rc1` → `1.0.0-rc1`). Pour
  le reproduire en local, hors du dépôt :

  ```bash
  .venv/bin/python outils/construire_site.py --sortie /chemin/hors/depot/site
  ```
