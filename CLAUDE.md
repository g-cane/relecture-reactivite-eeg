# Règles du dépôt `relecture-reactivite-eeg` (à lire avant toute action)

Ce dépôt contient **uniquement du code** : une application web statique (GitHub Pages) et des scripts Python. Ils servent à faire relire à l'aveugle la réactivité EEG de la cohorte PRONOSTICLINIC. La spécification complète est dans `CAHIER_DES_CHARGES.md`. En cas de doute, c'est elle qui fait foi ; si elle est ambiguë, demande.

## Interdits absolus

1. **Aucune donnée patient dans le dépôt**, sous aucune forme, même chiffrée. Cela vaut pour les commits, l'historique, les issues, les pull requests, les Actions et leurs artefacts, et le site Pages.
2. **Tu n'accèdes jamais** :
   - au dossier des EDF ;
   - au dossier `PRONOSTICLINIC_stimulations` (sorties du pipeline) ;
   - à `relecture_secret\` ;
   - à `config_local.yaml` ;
   - à un fichier `TABLE_CORRESPONDANCE_*`.

   Ne demande pas à y accéder. Si tu as besoin d'une information sur les vraies données, demande à Grégoire de lancer `python preparation/preparer_segments.py --verifier` et de te coller la sortie : seulement des noms de colonnes, des effectifs, des noms de voies et une fréquence d'échantillonnage.
3. **Tu ne commites jamais** de fichier `.edf`, `.bdf`, `.fif`, `.h5`, `.hdf5`, `.npz`, `.npy`, `.mat`, `.csv`, `.xlsx`, `.relec` ou `.db`, ni `export_*.json`, ni graine, ni mot de passe, ni fichier de plus de 1 Mo. Le `.gitignore`, le hook `pre-commit` et la CI le bloquent : ne les contourne jamais (pas de `--no-verify`, pas de `git add -f`).
4. **Données de test** : synthétiques, générées à la volée par `preparation/generer_base_synthetique.py`, jamais committées.
5. **L'application web n'émet aucune requête réseau** hors de son origine : ni CDN, ni police distante, ni télémétrie. Toutes les dépendances sont incluses dans le build.
6. **Aveugle** : rien dans l'interface, le DOM, les noms ou la taille des fichiers ne doit révéler si un segment est vrai ou fantôme, son type, ou s'il est un doublon.
7. **Pas de levée d'aveugle** dans l'application.
8. **Rien qui renseigne les relecteurs** : le dépôt est public. Les paramètres du tirage (proportions de fantômes et de doublons, taille des blocs, effectifs) sont lus dans `config_local.yaml`, qui n'est pas versionné. Ne les écris jamais en dur ni dans la documentation. Teste-les avec des valeurs arbitraires.
9. Les numérotations NEU et RC sont indépendantes : ne jamais déduire l'une de l'autre.

## Façon de travailler

- Avance par **jalons** (§ 11 de la spécification). À la fin de chaque jalon, arrête-toi : résume ce qui est fait, ce qui est testé et ce qui reste, et attends la validation.
- Commence chaque jalon par un plan court.
- Écris les tests en même temps que le code. Ne déclare un jalon fini que si `pytest` et les tests web passent en local et dans la CI.
- Langue de l'interface, des messages et de la documentation : **français**.
- Clavier français (AZERTY) : pas de raccourci sur les chiffres de la rangée du haut.
- Avant chaque commit, lance la vérification d'absence de données (`pre-commit run --all-files`).
- Messages de commit courts, en français.
