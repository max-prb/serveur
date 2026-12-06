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
