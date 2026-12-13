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
web/                                  application (TypeScript + Vite)
tests/                                pytest ; données synthétiques générées à la volée
engagements/                          empreintes SHA-256 seulement
.github/workflows/                    garde-fous (+ gitleaks) et tests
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

## Base synthétique

Pour essayer les scripts sans aucune donnée réelle (dossier **hors du dépôt**,
vide ou inexistant) :

```bash
.venv/bin/python preparation/generer_base_synthetique.py /chemin/hors/depot/base --graine 1
```

Elle contient des EDF synthétiques, les tables du pipeline avec les colonnes
attendues, un `config_local.yaml` de test (paramètres arbitraires) et la vérité
de terrain du générateur.
