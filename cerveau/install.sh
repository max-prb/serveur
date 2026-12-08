#!/usr/bin/env bash
# 2e cerveau : un wiki Markdown dans ~/cerveau, rangé chaque nuit à 3 h par le modèle d'Anna,
# synchronisé avec Obsidian sur ton PC par Syncthing (par Tailscale, rien ne passe par un service payant).
# Usage : sudo bash cerveau/install.sh                    (installe, et affiche l'identifiant Syncthing du serveur)
#         sudo bash cerveau/install.sh IDENTIFIANT-DU-PC  (partage le dossier avec ton PC)
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash cerveau/install.sh"; exit 1; }
USER_NAME="${SUDO_USER:?Lance avec sudo depuis ton compte}"
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"
ICI="$(cd "$(dirname "$0")" && pwd)"
CODE=/opt/homelab/cerveau
VAULT="$HOME_DIR/cerveau"
PC="${1:-}"
en_user() { sudo -u "$USER_NAME" -H bash -c "$1"; }

echo "==> Paquets"
command -v syncthing >/dev/null && command -v git >/dev/null || { apt-get update; DEBIAN_FRONTEND=noninteractive apt-get -y install syncthing git; }

echo "==> Code"
mkdir -p "$CODE"
cp "$ICI/cerveau.py" "$CODE/"

echo "==> Dossier $VAULT (tes pages existantes ne sont pas touchées)"
en_user "mkdir -p '$VAULT'/{moi,projets,personnes,sujets,activites,comparaisons,boite,sources} && chmod 700 '$VAULT' && cp -n '$ICI'/modele/{AGENTS.md,README.md,.stignore,.gitignore} '$VAULT/'"

# Le même modèle qu'Anna
MODELE=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('modele',''))" "$HOME_DIR/anna/config.json" 2>/dev/null || true)
MODELE=${MODELE:-orcarouter/Qwen3.8-27B-Uncensored:iq4_xs}

echo "==> Rangement chaque nuit à 3 h (avant la sauvegarde de 4 h)"
cat > /etc/systemd/system/cerveau.service <<UNIT
[Unit]
Description=2e cerveau : rangement de la nuit
After=ollama.service

[Service]
Type=oneshot
User=$USER_NAME
Environment=CERVEAU=$VAULT
Environment=CERVEAU_MODELE=$MODELE
Environment=CERVEAU_ANNA=$HOME_DIR/anna/historique.db
ExecStart=/usr/bin/python3 $CODE/cerveau.py nuit
UNIT
cat > /etc/systemd/system/cerveau.timer <<UNIT
[Unit]
Description=2e cerveau chaque nuit

[Timer]
OnCalendar=*-*-* 03:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now cerveau.timer >/dev/null

echo "==> Syncthing"
systemctl enable --now "syncthing@$USER_NAME" >/dev/null
for _ in $(seq 30); do en_user "syncthing cli show system" >/dev/null 2>&1 && break; sleep 1; done
ID=$(en_user "syncthing cli show system" | python3 -c "import json,sys; print(json.load(sys.stdin)['myID'])")
en_user "syncthing cli config folders list" | grep -qx cerveau \
  || en_user "syncthing cli config folders add --id cerveau --label Cerveau --path '$VAULT'"
if [ -n "$PC" ]; then
  en_user "syncthing cli config devices list" | grep -qx "$PC" \
    || en_user "syncthing cli config devices add --device-id '$PC' --name PC"
  en_user "syncthing cli config folders cerveau devices list" | grep -qx "$PC" \
    || en_user "syncthing cli config folders cerveau devices add --device-id '$PC'"
  echo "Dossier partagé avec ton PC. Dans Syncthing sur le PC, accepte le dossier « Cerveau »."
fi

echo
echo "2e cerveau prêt : $VAULT"
echo "Identifiant Syncthing du serveur (à ajouter sur ton PC) :"
echo "  $ID"
echo "Adresse du serveur à mettre sur le PC : tcp://$(hostname):22000"
echo "Pour lui poser une question depuis le terminal : python3 $CODE/cerveau.py demander \"ta question\""
