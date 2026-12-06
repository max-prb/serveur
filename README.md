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
