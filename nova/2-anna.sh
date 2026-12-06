#!/usr/bin/env bash
# Étape 2b : Anna (Nova) sur le serveur : interface web sur PC et téléphone, voix Chatterbox (Piper en secours),
# micro et caméra du navigateur, accès https par Tailscale avec le mot de passe du tableau de bord.
# Usage : sudo bash nova/2-anna.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash nova/2-anna.sh"; exit 1; }
USER_NAME="${SUDO_USER:?Lance avec sudo depuis ton compte}"
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"
ICI="$(cd "$(dirname "$0")" && pwd)"
ANNA="$HOME_DIR/anna"
BRANCHE=claude/laughing-archimedes-squ8sm
MODEL=orcarouter/Qwen3.8-27B-Uncensored:iq4_xs
UV="$HOME_DIR/.local/bin/uv"
en_user() { sudo -u "$USER_NAME" -H bash -c "$1"; }

echo "==> Paquets"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get -y install git gh stockfish openssh-server ffmpeg

echo "==> Code d'Anna (dépôt privé : connexion à GitHub)"
if [ ! -d "$ANNA/.git" ]; then
  en_user "gh auth status >/dev/null 2>&1 || gh auth login --hostname github.com --git-protocol https --web"
  en_user "gh auth setup-git && git clone -b $BRANCHE https://github.com/max-prb/nova-app.git '$ANNA'"
else
  en_user "git -C '$ANNA' pull"
fi

echo "==> Python et dépendances d'Anna"
en_user "command -v '$UV' >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh"
en_user "cd '$ANNA' && '$UV' venv --python 3.12 --allow-existing venv && '$UV' pip install --python venv/bin/python -r requirements.txt"
"$ANNA/venv/bin/playwright" install-deps chromium
en_user "'$ANNA/venv/bin/playwright' install chromium"

echo "==> Chatterbox, la voix (environ 5 Go)"
en_user "cd '$ANNA' && '$UV' venv --python 3.12 --allow-existing venv-chatterbox && '$UV' pip install --python venv-chatterbox/bin/python chatterbox-tts 'setuptools<81'"  # setuptools : pkg_resources, dont le filigrane perth a besoin
# Chatterbox (torch 2.6) ne connaît pas encore la RTX 5050 : il tourne sur la RTX 4070
GPU_VOIX=$(nvidia-smi --query-gpu=name,uuid --format=csv,noheader | grep -i 4070 | head -1 | cut -d, -f2 | xargs || true)

echo "==> Ollama : moins de mémoire vidéo par conversation, pour laisser de la place à la voix"
mkdir -p /etc/systemd/system/ollama.service.d
cat > /etc/systemd/system/ollama.service.d/memoire.conf <<UNIT
[Service]
Environment=OLLAMA_FLASH_ATTENTION=1
Environment=OLLAMA_KV_CACHE_TYPE=q8_0
UNIT

echo "==> Réglages d'Anna"
en_user "python3 '$ICI/regler-modele.py' '$ANNA/config.json' '$MODEL'"

echo "==> Accès https par Tailscale (micro et caméra du téléphone l'exigent)"
DNS=$(tailscale status --json | python3 -c "import json,sys; print(json.load(sys.stdin)['Self']['DNSName'].rstrip('.'))")
echo "Si un lien s'affiche, ouvre-le et active HTTPS, puis reviens ici."
tailscale serve --bg --https=443 http://127.0.0.1:8080
tailscale serve --bg --https=8443 http://127.0.0.1:8000

echo "==> Service Anna (démarre tout seul)"
cat > /etc/systemd/system/anna.service <<UNIT
[Unit]
Description=Anna, l'IA du serveur
After=network-online.target ollama.service homelab-dashboard.service

[Service]
User=$USER_NAME
WorkingDirectory=$ANNA
Environment=ANNA_TABLEAU=http://127.0.0.1:8080
Environment=ANNA_CONNEXION=https://$DNS/login
Environment=PYTHON_KEYRING_BACKEND=keyrings.alt.file.PlaintextKeyring
Environment=CUDA_DEVICE_ORDER=PCI_BUS_ID
Environment=CUDA_VISIBLE_DEVICES=$GPU_VOIX
ExecStart=$ANNA/venv/bin/python server.py
Restart=always

[Install]
WantedBy=multi-user.target
UNIT

echo "==> Tableau de bord : lien vers Anna"
cp "$ICI/../dashboard/"{server.py,index.html} /opt/homelab/dashboard/

systemctl daemon-reload
systemctl restart ollama homelab-dashboard
systemctl enable --now anna
systemctl restart anna

echo
echo "Terminé !"
echo "  Tableau de bord : https://$DNS"
echo "  Anna            : https://$DNS:8443"
echo "La première fois, Anna télécharge sa voix (environ 3 Go) : la voix Piper parle en attendant."
