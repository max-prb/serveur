# Pour une nouvelle session Claude

Ce dépôt est **public** : n'y mettre aucun nom, email, adresse Tailscale, clé ou mot de passe.

Le dossier de passation complet (état du projet, architecture, design, tests, règles, suite) est dans le dépôt privé `max-prb/nova-app`, fichier `PASSATION.md`, branche `claude/laughing-archimedes-squ8sm`. Attache ce dépôt et lis ce fichier avant tout travail.

En bref : `dashboard/` (tableau de bord, `python3 -m pytest -q dashboard/test_server.py`), `apps/` (applis Docker), `nova/` (installation d'Anna), `coach/` (Coach Valorant, appli à part d'Anna : `python3 -m pytest -q coach/`, installé par `sudo bash coach/install.sh`), `cerveau/` (2e cerveau : `python3 -m pytest -q cerveau/`, installé par `sudo bash cerveau/install.sh`), `nas/` (disques durs du serveur : `sudo bash nas/install.sh`), `apps/minecraft` (seule appli ouverte sur Internet). Travailler sur la branche `claude/laughing-archimedes-squ8sm`. Répondre en français simple, avec des commandes prêtes à copier.
