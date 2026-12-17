# Engagements

Ce dossier ne contient que des **empreintes SHA-256**, committées **avant** la
première lecture (CAHIER_DES_CHARGES.md, § 1.6 et § 4.7). Elles prouvent, avec
l'horodatage git, que le tirage était figé, sans rien en révéler.

- `phaseX.json` : écrit par `preparation/preparer_segments.py`.
- `verrou_phaseX.json` : écrit par `suivi/lever_aveugle.py`, avant la fusion.
- `protocole.json` : écrit par `preparation/engager_protocole.py`. C'est une
  liste **en ajout seul** d'entrées `{version, date, nom_fichier, sha256}`, une
  par version du protocole (1.0, puis les amendements 1.1, 1.2…). Le garde-fou
  refuse, au commit comme dans l'historique, toute entrée modifiée ou supprimée.
  `nom_fichier` est le seul texte admis : un nom de `.pdf` en lettres ASCII,
  chiffres, `.`, `_` ou `-`.

Le garde-fou (`outils/verifier_absence_donnees.py`) refuse tout autre contenu :
les valeurs permises sont des empreintes hexadécimales de 64 caractères, une
date ISO 8601, un numéro de version, un identifiant de commit et le numéro de
phase. Aucun effectif, aucune proportion, aucun texte libre.

Les secrets de faible entropie (graine) ne sont engagés que **salés** :
SHA-256(graine ‖ sel aléatoire de 32 octets), le sel étant publié à la levée
d'aveugle avec la graine.
