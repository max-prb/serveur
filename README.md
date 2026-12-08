# Serveur maison : bureau simple

Ajoute à Ubuntu Server un bureau léger (XFCE) avec trois raccourcis : **Terminal**, **Firefox**, **Claude Code**.
Installe aussi les pilotes NVIDIA pour la RTX 4070 et la RTX 5050.

## Installation (depuis le terminal du serveur)

```bash
curl -fsSL https://raw.githubusercontent.com/max-prb/serveur/claude/laughing-archimedes-squ8sm/install.sh -o install.sh
sudo bash install.sh
sudo reboot
```

Après le redémarrage : connecte-toi, puis double-clique sur une icône du bureau.
La première fois, XFCE demande de confirmer chaque raccourci : clique sur « Marquer comme exécutable » / « Lancer ».

Vérifier les cartes graphiques : `nvidia-smi` dans le Terminal.

## Étape 1 : tableau de bord

Composants (processeur, deux cartes graphiques, mémoire, SSD) avec usage et température, terminal et Claude Code dans le navigateur.

```bash
git clone -b claude/laughing-archimedes-squ8sm https://github.com/max-prb/serveur.git
sudo bash serveur/dashboard/install.sh
```

- Écran du serveur : http://localhost:8080 (Firefox l'ouvre tout seul à la connexion)
- PC / téléphone (Tailscale installé et connecté au même compte) : http://homelab:8080

Auto-vérification du code : `python3 dashboard/test_server.py`

### Démarrage sans mot de passe + page Wi-Fi

Wi-Fi et Tailscale actifs dès l'allumage (aucune session à ouvrir), session ouverte toute seule sur l'écran, et page **Wi-Fi** dans le tableau de bord pour changer de réseau. À lancer devant le serveur (le Wi-Fi peut couper quelques secondes) :

```bash
cd ~/serveur && git pull && sudo bash dashboard/reseau.sh
```

### Améliorations du tableau de bord

Services (démarrer, arrêter, journal), processus, IA (modèles Ollama), commandes favorites, système (redémarrer/veille/éteindre, mode éco, mises à jour, alertes sur le téléphone avec l'appli ntfy), historique 24 h / 7 jours, consommation et coût, appli pour téléphone, bureau à distance avec Firefox, sauvegarde chaque nuit (mots de passe, Anna, réglages) dans `/srv/sauvegardes`.

```bash
cd ~/serveur && git pull && sudo bash dashboard/ameliorations.sh
```

### Applications (AdGuard, ComfyUI, Jellyfin, Navidrome, Immich, Vaultwarden, Paperless, Home Assistant, Actual, Speedtest)

```bash
cd ~/serveur && git pull && sudo bash apps/install.sh
```

Une seule : `sudo bash apps/install.sh jellyfin`. Tout se gère ensuite dans le tableau de bord > Applications.

## Étape 2 : Anna (Nova)

1. `sudo bash nova/1-ollama.sh` : SSD entier, Ollama, modèle Qwen3.8 27B iq4_xs.
2. `sudo bash nova/2-anna.sh` : Anna (dépôt privé `nova-app`), voix Chatterbox + Piper, https par Tailscale.
   - Tableau de bord : `https://homelab.<ton-tailnet>.ts.net` · Anna : même adresse, port `:8443`
3. Mémoire d'Anna depuis le PC Windows (Anna fermée sur le PC, Tailscale installé dessus), dans PowerShell, dans le dossier d'Anna :
   `scp -r historique.db config.json avatars animations voix lucide@homelab:~/anna/`
   puis sur le serveur : `sudo bash nova/3-migrer.sh`

## 2e cerveau

Un wiki personnel en fichiers Markdown (`~/cerveau`), rangé chaque nuit à 3 h par le modèle d'Anna à partir de tes conversations avec elle et de la boîte de dépôt (`boite/`). Synchronisé avec Obsidian sur le PC par Syncthing. Anna le consulte avec l'outil `cerveau`.

```bash
cd ~/serveur && git pull && sudo bash cerveau/install.sh
```

Puis, avec l'identifiant Syncthing du PC : `sudo bash cerveau/install.sh IDENTIFIANT-DU-PC`. Tests : `python3 -m pytest -q cerveau/`.
